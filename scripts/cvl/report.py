"""Metrics and recovery are independent of GPU and Colab."""
import csv
import hashlib
import io
import json
import math
import statistics
from collections import defaultdict

from PIL import Image, PngImagePlugin


def metrics(rows):
    n = len(rows)
    chars = sum(len(row["text"]) for row in rows)
    words = sum(len(row["text"].split()) for row in rows)
    result = dict(lines=n, writers=len({r["writer"] for r in rows}), characters=chars, words=words)
    if not n:
        return result
    for stage in ("first", "final", "real"):
        distances = [r[stage + "_char_edits"] for r in rows]
        result[stage + "_cer_pct"] = round(100 * sum(distances) / chars, 3)
        result[stage + "_wer_pct"] = round(100 * sum(r[stage + "_word_edits"] for r in rows) / words, 3)
        result[stage + "_exact_pct"] = round(100 * distances.count(0) / n, 3)
    times = sorted(r["render_s"] for r in rows)
    styles = [r["style_distance"] for r in rows if r["style_distance"] is not None]
    result.update(
        review_lines=sum(r["final_char_edits"] > 0 for r in rows),
        blank_lines=sum(r["blank"] for r in rows),
        mean_style_distance=round(statistics.mean(styles), 4) if styles else None,
        style_pairs=len(styles),
        mean_render_s=round(statistics.mean(times), 3),
        median_render_s=round(statistics.median(times), 3),
        p95_render_s=times[math.ceil(n * .95) - 1],
        mean_evaluation_s=round(statistics.mean(r["total_s"] for r in rows), 3),
    )
    return result


def csv_bytes(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
    writer.writeheader()
    for row in rows:
        # Avoid formulas from arbitrary OCR strings when opening a CSV.
        writer.writerow({k: "'" + v if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                         else v for k, v in row.items()})
    return stream.getvalue().encode("utf-8-sig")


def reports(rows, available):
    summary = dict(metrics(rows), available=available, remaining=available - len(rows))
    files = {"summary.json": json.dumps(summary, indent=2).encode()}
    if rows:
        bands = []
        for low, high in [(1, 35), (36, 45), (46, 61)]:
            subset = [r for r in rows if low <= len(r["text"]) <= high]
            if subset:
                bands.append(dict(characters_per_line=f"{low} to {high}", **metrics(subset)))
        files["by_length.csv"] = csv_bytes(bands)
        groups = defaultdict(list)
        lines = []
        for row in rows:
            groups[row["writer"]].append(row)
            lines.append(dict(row, cer_pct=round(100 * row["final_char_edits"] / len(row["text"]), 3),
                              wer_pct=round(100 * row["final_word_edits"] / len(row["text"].split()), 3),
                              review=bool(row["final_char_edits"])))
        files["per_line.csv"] = csv_bytes(lines)
        files["per_writer.csv"] = csv_bytes([dict(writer=w, **metrics(group))
                                            for w, group in sorted(groups.items())])
    return files


def checkpoint(row, png):
    # A single Drive upload commits the selected image and every score together.
    if hashlib.sha256(png).hexdigest() != row["image_sha256"]:
        raise ValueError("The selected image has changed.")
    info = PngImagePlugin.PngInfo()
    info.add_text("evaluation", json.dumps(row, allow_nan=False))
    buf = io.BytesIO()
    with Image.open(io.BytesIO(png)) as im:
        im.save(buf, format="PNG", pnginfo=info)
    return buf.getvalue()


def restore(store, cases, run_id):
    cached = {}
    if "index.json" in store.files:
        try:
            index = json.loads(store.read("index.json"))
            if isinstance(index, dict):
                cached = index
        except (ValueError, UnicodeError):
            print("Rebuilding the index from PNG files.")
    rows = {}
    for case in cases:
        key = case["case"]
        name = key + ".png"
        if name not in store.files:
            continue
        checksum = store.files[name]["md5Checksum"]
        row = cached.get(key)
        if not isinstance(row, dict) or row.get("png_md5") != checksum:
            try:
                with Image.open(io.BytesIO(store.read(name))) as im:
                    row = json.loads(im.info["evaluation"])
                    im.verify()
            except (OSError, KeyError, ValueError, SyntaxError):
                print("Invalid checkpoint, will repeat", key)
                continue
        if (isinstance(row, dict) and row.get("run_id") == run_id
                and all(row.get(k) == v for k, v in case.items())):
            rows[key] = dict(row, png_md5=checksum)
    return rows


def capacity(seconds_left, durations):
    """Reserve time for reports and allow for variable inference and upload costs."""
    recent = durations[-20:]
    estimate = max(1, 1.2 * statistics.mean(recent)) if recent else 30
    return max(0, int((seconds_left - 90) / estimate))
