"""Select the closest OCR transcription among an initial line and one retry."""

from concurrent.futures import CancelledError
import time
import json
import os
from pathlib import Path
import subprocess


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        new_row = [i]
        for j, right in enumerate(b, 1):
            new_row.append(
                min(row[j] + 1, new_row[-1] + 1, row[j - 1] + (left != right))
            )
        row = new_row
    return row[-1]


def run_worker(args, *, stop=None, **options):
    if stop is None:
        return subprocess.run(args, **options)
    if stop.is_set():
        raise CancelledError()
    timeout = options.pop("timeout")
    data = options.pop("input", None)
    options.pop("check")
    options.pop("capture_output")
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        args,
        stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **options,
    ) as child:
        try:
            while True:
                if stop.is_set():
                    raise CancelledError()
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(args, timeout)
                try:
                    stdout, stderr = child.communicate(input=data, timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    data = None
            result = subprocess.CompletedProcess(args, child.returncode, stdout, stderr)
            result.check_returncode()
            return result
        finally:
            if child.poll() is None:
                if os.name == "nt":
                    # The venv launcher can own a separate Python inference process.
                    subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"],
                                   capture_output=True, check=False)
                if child.poll() is None:
                    child.kill()
                child.communicate()


def _recognize(command, items, stop=None):
    process = run_worker(
        [*command, "read"],
        stop=stop,
        input=json.dumps({"images": [i["output"] for i in items]}),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=120 + 40 * len(items),
    )
    result = json.loads(process.stdout)
    if (
        not isinstance(result, list)
        or len(result) != len(items)
        or any(not isinstance(s, str) for s in result)
    ):
        raise ValueError("The handwriting recognizer returned an invalid line list.")
    return result


def render_verified(command, manifest, items, ocr_command, stop=None):
    def render(path, count, *options):
        run_worker(
            [*command, "--manifest", str(path), *options],
            stop=stop,
            check=True,
            capture_output=True,
            timeout=180 + 180 * count,
        )

    render(manifest, len(items))
    if not ocr_command:
        return []
    recognized = _recognize(ocr_command, items, stop)
    retries = []
    originals = []
    for item, decoded in zip(items, recognized):
        distance = edit_distance(item["text"], decoded)
        if distance:
            output = Path(item["output"])
            retries.append(
                dict(item, output=str(output.with_name("retry-" + output.name)))
            )
            originals.append((output, distance))
    if not retries:
        return []
    second = manifest.with_name("retry.json")
    second.write_text(json.dumps(retries), encoding="utf-8")
    render(second, len(retries), "--seed", "1729")
    unresolved = []
    for item, (original, previous), decoded in zip(
        retries, originals, _recognize(ocr_command, retries, stop)
    ):
        distance = edit_distance(item["text"], decoded)
        if distance < previous:
            os.replace(item["output"], original)
        if distance:
            unresolved.append(int(original.stem.split("-")[-1]) + 1)
    return unresolved

def _ink_features(path):
    """Simple reference descriptors measured at the generator's 64-pixel line height."""
    from PIL import Image, ImageChops, ImageOps

    with Image.open(path) as image:
        gray = image.convert("L")
    gray.thumbnail((2048, 512))
    width = max(1, min(8192, round(gray.width * 64 / gray.height)))
    ink = gray.resize((width, 64), Image.Resampling.LANCZOS).point(lambda p: 255 if p < 150 else 0)
    box = ink.getbbox()
    if not box:
        return None
    ink = ink.crop(box)
    area = ink.histogram()[255]
    padded = ImageOps.expand(ink, border=4)
    perimeter = sum(
        ImageChops.difference(padded, ImageChops.offset(padded, dx, dy)).histogram()[255]
        for dx, dy in ((1, 0), (0, 1))
    )
    # The centroid of overlaps across diagonal shifts approximates stroke lean.
    overlaps = [ImageChops.multiply(padded, ImageChops.offset(padded, dx, 3)).histogram()[255]
                for dx in range(-3, 4)]
    lean = sum(dx * value for dx, value in zip(range(-3, 4), overlaps)) / max(1, sum(overlaps))
    return area / max(1, perimeter), lean, area / (ink.width * ink.height)


def _style_difference(path, reference):
    features = _ink_features(path)
    if not features or not reference:
        return float("inf")
    thickness, lean, density = features
    return abs(thickness / reference[0] - 1) + abs(lean - reference[1]) + abs(density - reference[2])


def render_quality(command, manifest, items, ocr_command, stop=None, extra_budget=1800, alternate_command=None):
    """Always finish the first pass. Use the remaining target time for comparison passes."""
    start = time.monotonic()

    def generate(path, count, steps, seed):
        run_worker([*command, "--steps", str(steps), "--seed", str(seed), "--manifest", str(path)],
                   stop=stop, check=True, capture_output=True, timeout=240 + count * 360)

    generate(manifest, len(items), 50, 42)
    if not ocr_command:
        return []
    refs = [_ink_features(item["reference"]) for item in items]

    def scores(batch, indices):
        readings = _recognize(ocr_command, batch, stop)
        return [(edit_distance(item["text"], reading), _style_difference(item["output"], refs[idx]))
                for item, idx, reading in zip(batch, indices, readings)]

    indices = list(range(len(items)))
    best = scores(items, indices)
    first_time = time.monotonic() - start
    passes = [(15, 42), (50, 1729), (50, 8191)]
    if alternate_command:
        passes.insert(0, (0, 0))
    for attempt, (steps, seed) in enumerate(passes, 1):
        if seed == 8191:
            indices = [idx for idx in indices if best[idx][0]]
        # Prioritize lines with transcription errors when only part of a pass fits.
        remaining = extra_budget - (time.monotonic() - start)
        estimated = max(1, first_time / len(items) * (0.35 + 0.65 * steps / 50))
        if steps == 0:
            estimated = max(90, first_time / len(items) * 2)
        capacity = max(0, int(remaining / estimated))
        selected = sorted(indices, key=lambda idx: (-best[idx][0], idx))[:capacity]
        if not selected:
            continue
        batch = [dict(items[idx], output=str(manifest.parent / f"variant-{attempt}-{idx}.png"))
                 for idx in selected]
        if seed == 8191:
            # The fixed training canvas often repeats the end of short lines.
            # Keep a narrower version only if its verified score improves.
            for item in batch:
                item["width_px"] = min(1024, max(256, ((len(item["text"]) * 28 + 63) // 64) * 64))
        candidate_manifest = manifest.with_name(f"variant-{attempt}.json")
        candidate_manifest.write_text(json.dumps(batch), encoding="utf-8")
        if steps:
            generate(candidate_manifest, len(batch), steps, seed)
        else:
            run_worker([*alternate_command, "--manifest", str(candidate_manifest)], stop=stop,
                       check=True, capture_output=True, timeout=240 + 480 * len(batch))
        for idx, item, score in zip(selected, batch, scores(batch, selected)):
            if score < best[idx]:
                os.replace(item["output"], items[idx]["output"])
                best[idx] = score
    return [int(Path(item["output"]).stem.split("-")[-1]) + 1
            for item, score in zip(items, best) if score[0]]
