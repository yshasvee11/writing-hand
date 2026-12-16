"""Generate handwritten lines with the pinned DiffBrush IAM model on CPU or CUDA."""

import argparse
import hashlib
import json
import os
import pickle
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
import torch
from PIL import Image

GLYPH_SHA256 = "0804979068f0d169b343fbe0fe8d7ff478165d07a671fcf52e20f625db8e7f9f"
IAM_ALPHABET = (
    " _!\"#&'()*+,-./0123456789:;?ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
)


def load_model(upstream, weights, device="cpu"):
    glyph_data = (upstream / "files/unifont.pickle").read_bytes()
    if hashlib.sha256(glyph_data).hexdigest() != GLYPH_SHA256:
        raise ValueError("Unexpected glyph asset. Check the upstream revision.")
    sys.path.insert(0, str(upstream.resolve()))
    from diffusers import AutoencoderKL
    from models.diffusion import Diffusion
    from models.unet import UNetModel

    symbols = {int(row["idx"][0]): row["mat"] for row in pickle.loads(glyph_data)}
    with torch.device("meta"):
        model = UNetModel(
            in_channels=4,
            model_channels=512,
            out_channels=4,
            num_res_blocks=1,
            attention_resolutions=(1, 1),
            channel_mult=(1, 1),
            num_heads=4,
            context_dim=512,
            nb_classes=496,
        )
    state = torch.load(
        weights / "DiffBrush-ckpt.pt", weights_only=True, mmap=True, map_location="cpu"
    )
    model.load_state_dict(state, strict=True, assign=True)
    model.eval().to(device)
    vae = (
        AutoencoderKL.from_pretrained(str(weights / "vae"), local_files_only=True)
        .eval()
        .to(device)
    )
    diffusion = Diffusion(device=device)
    return symbols, model, vae, diffusion


from functools import lru_cache


@lru_cache(maxsize=12)
def reference_tensor(raw):
    from io import BytesIO

    with Image.open(BytesIO(raw)) as image:
        gray = image.convert("L")
        width = max(1, round(gray.width * 64 / gray.height))
        gray = gray.resize((width, 64), Image.Resampling.LANCZOS)
        canvas = Image.new("L", (1024, 64), 255)
        canvas.paste(gray)
        return torch.from_numpy(np.array(canvas)).float()[None, None] / 255


def render_loaded(loaded, reference, text, destination, steps, seed, width_px=1024):
    symbols, model, vae, diffusion = loaded
    content = (
        1 - torch.from_numpy(np.stack([symbols[ord(c)] for c in text])).float()[None]
    )
    style = reference_tensor(reference.read_bytes())
    torch.manual_seed(seed)
    with torch.inference_mode():
        image = diffusion.ddim_sample(
            model,
            vae,
            1,
            torch.randn(1, 4, 8, width_px // 8, device=diffusion.device),
            style.to(diffusion.device),
            content.to(diffusion.device),
            steps,
            0,
        )[0]
    pixels = (image.mean(0).clamp(0, 1).cpu().numpy() * 255).round().astype(np.uint8)
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, suffix=".png", delete=False
    ) as tmp:
        temporary = Path(tmp.name)
    try:
        Image.fromarray(pixels).save(temporary)
        os.replace(temporary, destination)
    finally:
        temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--upstream", type=Path, default=Path("outputs/diffbrush-upstream")
    )
    parser.add_argument("--device", choices=("cpu", "cuda"), default="cpu")
    parser.add_argument("--weights", type=Path, default=Path("weights/diffbrush"))
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--text")
    parser.add_argument(
        "--manifest",
        type=Path,
        help="JSON array of text, reference, and output records",
    )
    parser.add_argument("--output", type=Path)
    parser.add_argument("--steps", type=int, default=50)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    started = time.monotonic()
    torch.set_num_threads(min(4, torch.get_num_threads()))
    if args.manifest:
        if any(item is not None for item in (args.reference, args.text, args.output)):
            parser.error("--manifest is exclusive with single-line arguments.")
        items = json.loads(args.manifest.read_text(encoding="utf-8"))
    else:
        if args.reference is None or args.output is None or args.text is None:
            parser.error("Specify --reference, --text and --output, or use --manifest.")
        items = [
            {"reference": args.reference, "text": args.text, "output": args.output}
        ]
    if (
        not isinstance(items, list)
        or not 1 <= len(items) <= 96
        or not 1 <= args.steps <= 1000
    ):
        parser.error("Supported limits are 1–96 lines and 1–1000 sampling steps.")
    for item in items:
        width = item.get("width_px", 1024)
        if type(width) is not int or not 128 <= width <= 1024 or width % 64:
            parser.error(
                "Line canvas width must be a multiple of 64 between 128 and 1024."
            )
        line = item["text"]
        if not line.strip() or len(line) > 61 or set(line) - set(IAM_ALPHABET):
            parser.error("Each line must contain 1–61 supported characters.")
    loaded = load_model(args.upstream, args.weights, args.device)
    for index, item in enumerate(items):
        render_loaded(
            loaded,
            Path(item["reference"]),
            item["text"],
            Path(item["output"]),
            args.steps,
            args.seed + item.get("seed_offset", index),
            item.get("width_px", 1024),
        )
    print(f"Saved {len(items)} line(s) in {time.monotonic() - started:.1f} seconds.")
