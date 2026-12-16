"""Score matched generator outputs in a worker manifest, including width and style drift."""

import argparse
import json
from pathlib import Path

from independent import encode, metrics, models, torch
from PIL import Image, ImageDraw, ImageFont


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "manifest",
        type=Path,
        help="List of text, reference, baseline and output file paths",
    )
    parser.add_argument("report", type=Path)
    parser.add_argument("--labels", nargs=2, metavar=("LEFT", "RIGHT"))
    args = parser.parse_args()
    torch.set_num_threads(4)
    htr, style = models()
    rows = []
    items = json.loads(args.manifest.read_text(encoding="utf8"))
    if args.labels:
        board = Image.new("RGB", (1680, 100 + len(items) * 144), "#f4f1eb")
        draw = ImageDraw.Draw(board)
        for x, label in zip([24, 854], args.labels):
            draw.text(
                (x, 22), label, fill="#222c35", font=ImageFont.load_default(size=32)
            )
        draw.text(
            (24, board.height - 28),
            "Synthetic handwriting  /  Matched prompts and reference crops",
            fill="#516070",
            font=ImageFont.load_default(size=15),
        )
    for number, item in enumerate(items):
        ref = encode(Path(item["reference"]).read_bytes(), htr, style)[1]
        row = {"text": item["text"]}
        if args.labels:
            y = 70 + number * 144
            draw.text(
                (24, y),
                item["text"],
                fill="#36424c",
                font=ImageFont.load_default(size=21),
            )
        for mode in ("baseline", "output"):
            path = Path(item[mode])
            with Image.open(path) as im:
                row[mode + "_width"] = im.width
                if args.labels:
                    x = 24 if mode == "baseline" else 854
                    draw.rectangle((x, y + 34, x + 800, y + 124), fill="white")
                    im.thumbnail((780, 72))
                    board.paste(im, (x + 10, y + 79 - im.height // 2))
            reading, embedding = encode(path.read_bytes(), htr, style)
            row[mode] = reading
            row[mode + "_cosine"] = float(embedding @ ref)
        rows.append(row)
    scores = {k: metrics(rows, k) for k in ("baseline", "output")}
    args.report.write_text(json.dumps({"rows": rows, "scores": scores}, indent=2))
    if args.labels:
        board.save(args.report.with_suffix(".png"))
    print(scores)


if __name__ == "__main__":
    main()
