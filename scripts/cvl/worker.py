"""One long-lived inference process. The notebook handles Drive between requests."""
import contextlib
import hashlib
import json
import sys
import time
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.diffbrush.render_line import load_model, render_loaded  # noqa: E402
from scripts.trocr import load_recognizer  # noqa: E402
from writing_hand.verification import (QUALITY_PASSES, candidate_rank, candidate_width,
                                       _ink_features, _style_difference, edit_distance)  # noqa: E402


def score(text, reading, prefix):
    return {
        prefix + "_ocr": reading,
        prefix + "_char_edits": edit_distance(text, reading),
        prefix + "_word_edits": edit_distance(text.split(), reading.split()),
    }


def evaluate(case, folder, loaded, read):
    start = time.monotonic()
    reference = folder / (case["reference"] + ".webp")
    real = folder / (case["case"] + ".webp")
    text = case["text"]
    features = _ink_features(reference)
    best = None
    result = {}
    # Same candidate schedule and tie-break as the studio, with a fixed budget per line.
    for i, (steps, seed) in enumerate(QUALITY_PASSES):
        width = candidate_width(text, seed, result.get("final_ocr", ""))
        if width is None:
            continue
        output = folder / f"sample-{i}.png"
        render_loaded(loaded, reference, text, output, steps, seed, width)
        with Image.open(output) as image:
            reading = read(image)
        rank = candidate_rank(text, reading, output, features)
        if i == 0:
            result.update(score(text, reading, "first"))
        if best is None or rank < best:
            best, selected = rank, output
            result.update(score(text, reading, "final"), steps=steps, seed=seed, width=width)
        result["candidates"] = result.get("candidates", 0) + 1
    result["render_s"] = round(time.monotonic() - start, 4)
    # Only now is the real target read. It cannot affect generation or selection.
    with Image.open(real) as image:
        result.update(score(text, read(image), "real"))
    ink, actual = _ink_features(selected), _ink_features(real)
    result["style_distance"] = round(_style_difference(selected, actual), 5) if ink and actual else None
    result["blank"] = int(ink is None)
    result["total_s"] = round(time.monotonic() - start, 4)
    result["image_sha256"] = hashlib.sha256(selected.read_bytes()).hexdigest()
    return dict(case, **result), selected


def main():
    folder, upstream, device = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
    with contextlib.redirect_stdout(sys.stderr):
        read = load_recognizer(device)
        loaded = load_model(upstream, ROOT / "weights/diffbrush", device)
    print("READY", flush=True)
    for line in sys.stdin:
        with contextlib.redirect_stdout(sys.stderr):
            result, selected = evaluate(json.loads(line), folder, loaded, read)
        print(json.dumps([result, selected.name]), flush=True)


if __name__ == "__main__":
    main()
