"""Paired layout test on unseen CVL pages. Uses identical real line ink on both sides."""

import argparse
import csv
import json
import random
import statistics
import sys
import xml.etree.ElementTree as ET
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
import itertools

from writing_hand import layout
from writing_hand.verification import edit_distance


def sheet(test, name):
    xml = test / "xml" / (name + "_attributes.xml")
    root = ET.fromstring(xml.read_text(encoding="cp1252"))
    lines = []
    for line in root.findall('.//{*}AttrRegion[@fontType="2"][@attrType="2"]'):
        points = line.findall("./{*}minAreaRect/{*}Point")
        xs, ys = zip(
            *[(round(float(p.get("x"))), round(float(p.get("y")))) for p in points]
        )
        text = " ".join(
            w.get("text", "") for w in line.findall('./{*}AttrRegion[@attrType="1"]')
        ).strip()
        if text:
            lines.append(
                {
                    "id": line.get("id"),
                    "confirmed": True,
                    "text": text,
                    "box": [min(xs), min(ys), max(xs), max(ys)],
                }
            )
    with Image.open(test / "pages" / (name + ".tif")) as src:
        paper = src.convert("RGB")
    geometry = layout.measure(paper, lines, {})
    if len(geometry["lines"]) != len(lines) or len(lines) < 3:
        raise ValueError("Insufficient line geometry")
    return paper, geometry, {tuple(l["box"]): l["text"] for l in lines}


def statistics_for(placements):
    xs, ys, rs, bs = zip(*(p["box"] for p in placements))
    bases = [p.get("baseline", p["box"][3]) for p in placements]
    return {
        "left": statistics.median(xs),
        "top": ys[0],
        "height": statistics.median(b - y for b, y in zip(bs, ys)),
        "pitch": statistics.median(v - u for u, v in itertools.pairwise(bases)),
        "right_variation": statistics.pstdev(rs),
    }


def actual(geo):
    sx, sy = layout.W / geo["size"][0], layout.H / geo["size"][1]
    return statistics_for(
        [
            {
                "box": [v * s for v, s in zip(l["box"], [sx, sy, sx, sy])],
                "baseline": l["baseline"] * sy,
            }
            for l in geo["lines"]
        ]
    )


def assess(test, writer, dest, rng, recognize):
    ref, geo, _ = sheet(test, writer + "-1")
    style = layout.settings([geo], {})
    # Freeze all settings before opening the second sheet.
    target, held, texts = sheet(test, writer + "-2")
    rows, raw = [], []
    for line in held["lines"]:
        gray = ImageOps.autocontrast(
            target.crop(line["box"]).convert("L"), cutoff=(0.2, 0)
        )
        gray.thumbnail((1080, 64))
        buffer = BytesIO()
        gray.save(buffer, "PNG")
        raw.append(buffer.getvalue())
        rows.append({"text": texts[tuple(line["box"])], "start": False})
    data = {
        "writer": writer,
        "reference": actual(geo),
        "held": actual(held),
        "lines": len(rows),
    }
    pages = {}
    for mode in ["grid", "personal"]:
        images, boxes = layout.compose(
            rows, raw, dict(style, personal=mode == "personal")
        )
        if len(images) != 1:
            raise ValueError("Different page count")
        pages[mode] = images[0]
        data[mode] = statistics_for(boxes)
        if recognize:
            readings = []
            for row, box, original in zip(rows, boxes, raw):
                before = recognize(Image.open(BytesIO(original)))
                after = recognize(images[0].crop(box["box"]))
                readings.append(
                    {
                        "prompt": row["text"],
                        "before": before,
                        "after": after,
                        "delta": edit_distance(row["text"], after)
                        - edit_distance(row["text"], before),
                    }
                )
            data[mode + "_ocr"] = readings
    dest.mkdir(parents=True, exist_ok=True)
    ref.thumbnail((1240, 1754))
    ref.save(dest / "reference.jpg", quality=93)
    data["A"] = rng.choice(["grid", "personal"])
    for mode, image in pages.items():
        image.save(dest / ("A.png" if data["A"] == mode else "B.png"))
    return data


def summarize(results):
    rng = random.Random(7398)
    report = {}
    for key in results[0]["held"]:
        errors = {
            mode: [abs(row[mode][key] - row["held"][key]) for row in results]
            for mode in ("reference", "grid", "personal")
        }
        delta = [a - b for a, b in zip(errors["personal"], errors["grid"])]
        bootstrap = sorted(
            statistics.mean(rng.choices(delta, k=len(delta))) for _ in range(2000)
        )
        report[key] = {
            mode: round(statistics.mean(values), 2) for mode, values in errors.items()
        }
        report[key]["paired_delta_ci95"] = [round(bootstrap[i], 2) for i in (49, 1949)]
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--skip", type=int, default=0)
    parser.add_argument("--count", type=int, default=10)
    parser.add_argument("--ocr", action="store_true")
    parser.add_argument("--output", type=Path, default=ROOT / "outputs/page-study")
    args = parser.parse_args()
    recognize = None
    if args.ocr:
        from independent import encode, models, torch

        torch.set_num_threads(4)
        htr, _ = models()

        @torch.inference_mode()
        def recognize(im):
            buffer = BytesIO()
            im.save(buffer, "PNG")
            return encode(buffer.getvalue(), htr, None)[0]

    test = ROOT / "dataset/cvl-database-1-1/cvl-database-1-1/testset"
    rng = random.Random(91370)
    writers = sorted(p.stem.split("-")[0] for p in (test / "pages").glob("*-1.tif"))
    rng.shuffle(writers)
    args.output.mkdir(parents=True, exist_ok=False)
    rows, failures = [], []
    for i, writer in enumerate(
        writers[args.skip : args.skip + args.count], args.skip + 1
    ):
        try:
            rows.append(
                dict(
                    pair=i,
                    **assess(
                        test, writer, args.output / f"pair-{i:03}", rng, recognize
                    ),
                )
            )
        except (OSError, ValueError) as exc:
            failures.append({"pair": i, "writer": writer, "error": str(exc)})
        (args.output / "key.json").write_text(
            json.dumps({"rows": rows, "failures": failures}, indent=2)
        )
    with (args.output / "ratings.csv").open("x", newline="") as f:
        out = csv.writer(f)
        out.writerow(
            [
                "pair",
                "resemblance A/B/tie",
                "legibility A/B/tie",
                "preference A/B/tie",
                "notes",
            ]
        )
        out.writerows([[r["pair"], "", "", "", ""] for r in rows])
    scores = summarize(rows) if rows else {}
    report = {"pairs": len(rows), "failures": failures, "errors_px": scores}
    if args.ocr:
        for mode in ("personal", "grid"):
            checks = [line for row in rows for line in row[mode + "_ocr"]]
            report[mode + "_ocr"] = {
                "lines": len(checks),
                "characters": sum(len(c["prompt"]) for c in checks),
                "additional_edits": sum(c["delta"] for c in checks),
                "worse": sum(c["delta"] > 0 for c in checks),
                "better": sum(c["delta"] < 0 for c in checks),
            }
    (args.output / "summary.json").write_text(json.dumps(report, indent=2))
    print(len(rows), "pairs", len(failures), "failures", scores)


if __name__ == "__main__":
    main()
