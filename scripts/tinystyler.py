"""Offline TinyStyler JSON worker. Input and output use UTF-8 on standard streams."""
import gc
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1] / "weights" / "tinystyler"


def rewrite(text, examples):
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Provide a nonempty text string.")
    if not isinstance(examples, list) or not 1 <= len(examples) <= 32:
        raise ValueError("Provide between one and 32 style examples.")
    if any(not isinstance(item, str) or not item.strip() for item in examples):
        raise ValueError("Each style example must be nonempty text.")
    weight_file = ROOT / "generator" / "tinystyler_model_weights.pt"
    if not weight_file.is_file():
        raise FileNotFoundError("Install the model artifacts with scripts/setup_tinystyler.py.")
    os.environ["HF_HUB_OFFLINE"] = "1"
    import torch
    from sentence_transformers import SentenceTransformer
    from transformers import AutoTokenizer, T5Config, T5ForConditionalGeneration

    torch.set_num_threads(min(4, os.cpu_count() or 1))
    device = "cuda" if torch.cuda.is_available() else "cpu"
    tokenizer = AutoTokenizer.from_pretrained(ROOT / "base", legacy=True, use_fast=False, local_files_only=True)
    tokens = tokenizer(text, return_tensors="pt").to(device)
    if tokens.input_ids.shape[1] > 512:
        raise ValueError("Source exceeds the 512-token paragraph limit.")
    with torch.inference_mode():
        encoder = SentenceTransformer(str(ROOT / "encoder"), device=device, local_files_only=True)
        style = encoder.encode(examples, convert_to_tensor=True, batch_size=1).mean(dim=0)
        del encoder
        gc.collect()
        # The authors' checkpoint includes the complete T5 and style projection.
        # Map it directly to avoid a redundant T5 download and parameter copy.
        config = T5Config.from_pretrained(ROOT / "base", local_files_only=True)
        with torch.device("meta"):
            model = T5ForConditionalGeneration(config)
            projection = torch.nn.Linear(768, config.d_model)
        state = torch.load(weight_file, map_location="cpu", mmap=True, weights_only=True)
        model.load_state_dict({k.removeprefix("model."): v for k, v in state.items()
                               if k.startswith("model.")}, assign=True)
        projection.load_state_dict({k.removeprefix("proj."): v for k, v in state.items()
                                    if k.startswith("proj.")}, assign=True)
        model.to(device).eval()
        projection.to(device).eval()
        source = model.get_input_embeddings()(tokens.input_ids)
        hint = projection(style).reshape(1, 1, -1)
        embeddings = torch.cat([hint, source], dim=1)
        mask = torch.ones(embeddings.shape[:2], device=device, dtype=torch.long)
        output = model.generate(inputs_embeds=embeddings, attention_mask=mask,
                                do_sample=False, max_new_tokens=min(512, 2 * source.shape[1] + 32))
    if output[0, -1].item() != tokenizer.eos_token_id:
        raise RuntimeError("Model stopped at its token limit. Use a shorter paragraph.")
    result = tokenizer.decode(output[0], skip_special_tokens=True).strip()
    if not result:
        raise RuntimeError("The model returned an empty rewrite.")
    return result


if __name__ == "__main__":
    try:
        request = json.loads(sys.stdin.buffer.read().decode("utf-8-sig"))
        result = rewrite(request["text"], request["examples"])
        sys.stdout.buffer.write(json.dumps({"text": result}).encode("utf-8"))
    except (OSError, KeyError, ValueError, TypeError, RuntimeError) as error:
        print(str(error), file=sys.stderr)
        sys.exit(1)

