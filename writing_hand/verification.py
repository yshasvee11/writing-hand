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


def run_worker(args, *, stop=None, poll=None, **options):
    if poll and stop is None:
        from threading import Event
        stop = Event()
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
                if poll:
                    poll()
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
        item["reading"] = decoded
        distance = edit_distance(item["text"], decoded)
        if distance:
            output = Path(item["output"])
            retry = dict(item, output=str(output.with_name("retry-" + output.name)))
            width = candidate_width(item["text"], FEEDBACK_SEED, decoded)
            if width is not None:
                retry["width_px"] = width
            retries.append(retry)
            originals.append((item,output, text_rank(item["text"], decoded)))
    if not retries:
        return []
    second = manifest.with_name("retry.json")
    second.write_text(json.dumps(retries), encoding="utf-8")
    render(second, len(retries), "--seed", "1729")
    unresolved = []
    for item, (source,original, previous), decoded in zip(
        retries, originals, _recognize(ocr_command, retries, stop)
    ):
        rank = text_rank(item["text"], decoded)
        if rank < previous:
            source.update(reading=decoded,seed=1729+item.get("seed_offset",0))
            os.replace(item["output"], original)
        if rank[0]:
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


FEEDBACK_SEED = 31415
QUALITY_PASSES = ((50, 42), (15, FEEDBACK_SEED), (15, 42), (50, 1729), (50, 8191))


def candidate_width(text, seed, reading):
    """Size an optional retry from the text recognized in the current candidate."""
    if seed == FEEDBACK_SEED:
        # Estimate the space the requested text needs at the observed writing
        # density. Ignore whitespace and punctuation-only OCR differences.
        wanted = sum(c.isalnum() for c in text)
        observed = sum(c.isalnum() for c in reading)
        if not wanted or observed <= wanted:
            return None
        blocks = round(16 * wanted / observed)
        return max(256, blocks * 64) if blocks < 16 else None
    if seed == 8191:
        if text == reading:
            return None
        return min(1024, max(256, ((len(text) * 28 + 63) // 64) * 64))
    return 1024


def text_rank(text, reading):
    return edit_distance(text, reading), edit_distance(text.split(), reading.split())


def candidate_rank(text, reading, output, reference):
    return (*text_rank(text, reading), _style_difference(output, reference))


def render_quality(command, manifest, items, ocr_command, stop=None, extra_budget=1800, alternate_command=None):
    """Always finish the first pass. Use the remaining target time for comparison passes."""
    start = time.monotonic()

    def generate(path, count, steps, seed):
        run_worker([*command, "--steps", str(steps), "--seed", str(seed), "--manifest", str(path)],
                   stop=stop, check=True, capture_output=True, timeout=240 + count * 360)

    generate(manifest, len(items), *QUALITY_PASSES[0])
    if not ocr_command:
        return []
    refs = [_ink_features(item["reference"]) for item in items]

    def scores(batch, indices):
        readings = _recognize(ocr_command, batch, stop)
        return [(candidate_rank(item["text"], reading, item["output"], refs[idx]), reading)
                for item, idx, reading in zip(batch, indices, readings)]

    indices = list(range(len(items)))
    best, readings = map(list, zip(*scores(items, indices)))
    for item,reading in zip(items,readings):
        item.update(reading=reading,steps=50,seed=42+item.get("seed_offset",0))
    first_time = time.monotonic() - start
    passes = list(QUALITY_PASSES[1:])
    if alternate_command:
        passes.insert(0, (0, 0))
    for attempt, (steps, seed) in enumerate(passes, 1):
        widths = {idx: candidate_width(items[idx]["text"], seed, readings[idx])
                  for idx in indices}
        eligible = [idx for idx in indices if widths[idx] is not None]
        # Prioritize lines with transcription errors when only part of a pass fits.
        remaining = extra_budget - (time.monotonic() - start)
        estimated = max(1, first_time / len(items) * (0.35 + 0.65 * steps / 50))
        if steps == 0:
            estimated = max(90, first_time / len(items) * 2)
        capacity = max(0, int(remaining / estimated))
        selected = sorted(eligible, key=lambda idx: (-best[idx][0], idx))[:capacity]
        if not selected:
            continue
        batch = [dict(items[idx], output=str(manifest.parent / f"variant-{attempt}-{idx}.png"))
                 for idx in selected]
        if steps:
            for item, idx in zip(batch, selected):
                item["width_px"] = widths[idx]
        candidate_manifest = manifest.with_name(f"variant-{attempt}.json")
        candidate_manifest.write_text(json.dumps(batch), encoding="utf-8")
        if steps:
            generate(candidate_manifest, len(batch), steps, seed)
        else:
            run_worker([*alternate_command, "--manifest", str(candidate_manifest)], stop=stop,
                       check=True, capture_output=True, timeout=240 + 480 * len(batch))
        for idx, item, (score, reading) in zip(selected, batch, scores(batch, selected)):
            if score < best[idx]:
                os.replace(item["output"], items[idx]["output"])
                items[idx].update(reading=reading,seed=seed+item.get("seed_offset",0),steps=steps,width=widths[idx])
                best[idx] = score
                readings[idx] = reading
    return [int(Path(item["output"]).stem.split("-")[-1]) + 1
            for item, score in zip(items, best) if score[0]]
