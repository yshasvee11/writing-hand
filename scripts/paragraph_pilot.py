"""Isolated paragraph-LDM pilot. Run inside the upstream environment with trusted weights."""

import argparse
import hashlib
import json
import os
import random
import sys
import tempfile
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageOps


def prepare(source, text, output):
    if not 2 <= len(text.splitlines()) <= 10 or any(
        len(line) > 61 for line in text.splitlines()
    ):
        raise ValueError("Use 2–10 explicit lines of at most 61 characters.")
    if not text.strip() or any(not (32 <= ord(c) < 127 or c == "\n") for c in text):
        raise ValueError("Use printable English text with explicit line breaks.")
    with Image.open(source) as image:
        style = ImageOps.pad(
            ImageOps.exif_transpose(image).convert("L"), (768, 768), color=255
        )
    output.mkdir(parents=True, exist_ok=False)
    style.save(output / "style.png")
    (output / "approved.txt").write_text(text, encoding="utf8")
    return style


def run(args, style, text):
    import numpy as np
    import torch
    from omegaconf import OmegaConf

    if not torch.cuda.is_available():
        raise RuntimeError("This upstream sampler requires CUDA.")
    with args.checkpoint.open("rb") as f:
        checksum = hashlib.file_digest(f, "sha256").hexdigest()
    if checksum != args.sha256:
        raise ValueError("Verify the trusted paragraph checkpoint before running it.")
    sys.path.insert(0, str(args.upstream))
    from src.SamplingModules import ConditionalSampler as sampler
    from src.utils.utils import instantiate_from_config

    config = OmegaConf.load(args.upstream / "configs/Diffusion/ldm/ours.yaml")
    config.params.ld_ckpt_path = str(args.checkpoint)

    # Bypass the upstream machine-specific working-directory lookup.
    def instantiate(application, filename, **kwargs):
        if application.replace("\\", "/") != "Diffusion/ldm" or filename != "ours.yaml":
            raise ValueError("Unexpected upstream sampler configuration")
        return instantiate_from_config(config, **kwargs)

    sampler.instantiate_completely = instantiate
    random.seed(args.seed)
    np.random.seed(args.seed)
    torch.manual_seed(args.seed)
    torch.cuda.reset_peak_memory_stats()
    start = time.monotonic()
    cwd = Path.cwd()
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "StyleExamples").mkdir()
        style.save(root / "StyleExamples/reference.png")
        try:
            os.chdir(root)
            sampler.start_sampling(
                batch_size=1,
                logdir=str(root / "results"),
                conditioning_string=text,
                diffusion_config="ours.yaml",
                set="test",
                remove_newline=False,
                steps=args.steps,
                guidanceScale=2.5,
                dl_config="demo.yaml",
                dl_apply="Dataloaders",
                from_example=True,
            )
        finally:
            os.chdir(cwd)
        torch.cuda.synchronize()
        seconds = time.monotonic() - start
        (sample,) = list((root / "results").glob("**/samples/*.png"))
        with Image.open(sample) as image:
            export = ImageOps.expand(image.convert("L"), (0, 0, 0, 32), fill=255)
        ImageDraw.Draw(export).text(
            (12, export.height - 23), "Synthetic handwriting / paragraph pilot", fill=40
        )
        export.save(args.output / "paragraph.png")
    report = {
        "model": checksum,
        "steps": args.steps,
        "seed": args.seed,
        "seconds": seconds,
        "gpu": torch.cuda.get_device_name(),
        "peak_bytes": torch.cuda.max_memory_allocated(),
        "review": [{"text": t, "transcription": None} for t in text.splitlines()],
    }
    (args.output / "review.json").write_text(json.dumps(report, indent=2))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("style", type=Path)
    p.add_argument("text", type=Path)
    p.add_argument("output", type=Path)
    p.add_argument("--upstream", type=Path, default=Path("outputs/paragraph-ldm"))
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--sha256")
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--steps", type=int, default=500)
    args = p.parse_args()
    text = args.text.read_text(encoding="utf8")
    style = prepare(args.style, text, args.output)
    if args.checkpoint:
        args.upstream = args.upstream.resolve()
        args.checkpoint = args.checkpoint.resolve()
        run(args, style, text)
    else:
        print("Inputs prepared. No GPU inference requested.")


if __name__ == "__main__":
    main()
