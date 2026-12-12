"""Run the installed, pinned Eruku model on local style images and text."""
import argparse
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[2]
WEIGHTS = ROOT / "weights" / "eruku"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    os.environ["HF_HUB_OFFLINE"] = "1"
    sys.path.insert(0, str(WEIGHTS))
    import torch
    from PIL import Image
    from release.configuration_eruku import ErukuConfig
    from release.modeling_eruku import ErukuForConditionalGeneration

    torch.set_num_threads(min(4, os.cpu_count() or 1))
    config = ErukuConfig.from_pretrained(WEIGHTS / "release", local_files_only=True)
    config.tokenizer_name_or_path = str(WEIGHTS / "tokenizer")
    config.t5_name_or_path = str(WEIGHTS / "t5")
    config.vae_name_or_path = str(WEIGHTS / "vae")
    model = ErukuForConditionalGeneration(config)
    # Newer Transformers versions re-tie the head during post_init. Eruku decodes hidden states.
    model.T5.lm_head = torch.nn.Identity()
    state = torch.load(WEIGHTS / "release" / "pytorch_model.bin", weights_only=True, mmap=True, map_location="cpu")
    model.load_state_dict(state, strict=True, assign=True)
    model.eval()
    with torch.inference_mode():
        for item in json.loads(args.manifest.read_text(encoding="utf-8")):
            torch.manual_seed(42)
            with Image.open(item["reference"]) as reference:
                image = model.generate_handwriting(style_image=reference, gen_text=item["text"],
                                                   style_text=item.get("reference_text", ""), cfg_scale=1.0, max_new_tokens=192)
            image.save(item["output"])


if __name__ == "__main__":
    main()
