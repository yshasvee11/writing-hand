"""Read handwriting lines with an installed, offline TrOCR checkpoint."""
import base64
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
os.environ["HF_HUB_OFFLINE"] = "1"


def load_recognizer(device="cpu"):
    import torch
    from transformers import TrOCRProcessor, VisionEncoderDecoderModel

    folder = ROOT / "weights" / "trocr"
    torch.set_num_threads(min(4, os.cpu_count() or 1))
    processor = TrOCRProcessor.from_pretrained(folder, local_files_only=True, use_fast=False)
    model = VisionEncoderDecoderModel.from_pretrained(folder, local_files_only=True).eval().to(device)

    @torch.inference_mode()
    def recognize(image):
        pixels = processor(images=image.convert("RGB"), return_tensors="pt").pixel_values
        ids = model.generate(pixels.to(device), max_new_tokens=96, num_beams=1)
        return processor.batch_decode(ids, skip_special_tokens=True)[0].strip()

    return recognize


def main():
    from PIL import Image
    request = json.load(sys.stdin)
    read = load_recognizer()
    if sys.argv[1:] == ["analyze"]:
        from writing_hand_enrollment import analyze_page
        result = analyze_page(base64.b64decode(request["image"], validate=True),
                              request["transcript"], recognizer=read)
    elif sys.argv[1:] == ["read"]:
        result = []
        for path in request["images"]:
            with Image.open(path) as image:
                result.append(read(image))
    else:
        raise ValueError("Choose analyze or read.")
    json.dump(result, sys.stdout)


if __name__ == "__main__":
    main()
