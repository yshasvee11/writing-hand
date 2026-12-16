"""Run a whole job in one model process, committing each selected line atomically."""

import argparse
import base64
import hashlib
import json
import sys
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.diffbrush.render_line import load_model, render_loaded
from scripts.trocr import load_recognizer
from writing_hand.verification import (
    QUALITY_PASSES,
    _ink_features,
    candidate_rank,
    candidate_width,
)


def generate(item, model, read, budget):
    target = item["text"]
    ref, dest = Path(item["reference"]), Path(item["output"])
    feature = _ink_features(ref)
    offset = item["seed_offset"]
    start = time.monotonic()
    best = None
    candidates = []
    passes = QUALITY_PASSES if item["quality"] else [(15, 42), (15, 1729)]
    for steps, seed in passes:
        if best and (best[0] == 0 or time.monotonic() - start > budget):
            break
        width = candidate_width(target, seed, candidates[0]["reading"] if best else "")
        if not item["quality"] and seed == 1729:
            reading = candidates[0]["reading"]
            width = candidate_width(target, 31415, reading) or candidate_width(
                target, 8191, reading
            )
        if not width:
            continue
        render_loaded(model, ref, target, dest, steps, seed + offset, width)
        with Image.open(dest) as image:
            reading = read(image)
        rank = candidate_rank(target, reading, dest, feature)
        choice = {
            "reading": reading,
            "steps": steps,
            "seed": seed + offset,
            "width": width,
            "image": base64.b64encode(dest.read_bytes()).decode(),
        }
        if best is None or rank < best:
            best = rank
            candidates.insert(0, choice)
        else:
            candidates.append(choice)
    winner = candidates[0]
    raw = base64.b64decode(winner["image"])
    dest.write_bytes(raw)
    data = {
        "key": item["key"],
        "digest": hashlib.sha256(raw).hexdigest(),
        "seconds": round(time.monotonic() - start, 3),
        "candidates": candidates[:3],
    }
    path = Path(item["checkpoint"])
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data), encoding="utf8")
    tmp.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--upstream", type=Path, default=ROOT / "outputs/diffbrush-upstream"
    )
    parser.add_argument("--device", choices=["cpu", "cuda"], default="cpu")
    parser.add_argument("--manifest", type=Path, required=True)
    args = parser.parse_args()
    items = json.loads(args.manifest.read_text(encoding="utf8"))
    read = load_recognizer(args.device)
    model = load_model(args.upstream, ROOT / "weights/diffbrush", args.device)
    deadline = time.monotonic() + 1800
    for i, item in enumerate(items):
        generate(
            item, model, read, max(0, (deadline - time.monotonic()) / (len(items) - i))
        )
        print(f"Saved line {i + 1} of {len(items)}", flush=True)


if __name__ == "__main__":
    main()
