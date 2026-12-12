"""Bounded, CPU-only page analysis with optional line recognition."""
from __future__ import annotations

from difflib import SequenceMatcher
from io import BytesIO
import math
import re
from statistics import median

from PIL import Image, ImageChops, ImageFilter, ImageOps, ImageStat, UnidentifiedImageError


def _runs(indices, merge_gap):
    spans = []
    for index in indices:
        if spans and index - spans[-1][1] <= merge_gap:
            spans[-1][1] = index + 1
        else:
            spans.append([index, index + 1])
    return spans


def _threshold(histogram):
    total = sum(histogram)
    overall = sum(i * count for i, count in enumerate(histogram))
    weight = weighted = 0
    best_score, threshold = -1, 127
    for i, count in enumerate(histogram):
        weight += count
        weighted += count * i
        if 0 < weight < total:
            score = (overall * weight - weighted * total) ** 2 / (weight * (total - weight))
            if score > best_score:
                best_score, threshold = score, i
    return threshold


def _ink_counts(mask, rows):
    # PIL's native box reduction gives mean ink density along each projection.
    w, h = mask.size
    size = (1, h) if rows else (w, 1)
    return mask.resize(size, Image.Resampling.BOX).tobytes()


def _deskew(mask):
    probe = mask.copy()
    probe.thumbnail((500, 700), Image.Resampling.BOX)

    def score(angle):
        rotated = probe.rotate(angle, resample=Image.Resampling.BILINEAR)
        counts = _ink_counts(rotated, True)
        return sum(value * value for value in counts)

    baseline = score(0)
    best, angle = max((score(a), a) for a in (-6, -4, -2, 0, 2, 4, 6))
    if not angle or best < baseline * 1.12:
        return mask, 0
    return mask.rotate(angle, resample=Image.Resampling.NEAREST, expand=True), angle


def _geometry(original):
    image = original.convert("L")
    image.thumbnail((1400, 1800), Image.Resampling.LANCZOS)
    w, h = image.size
    if ImageStat.Stat(image).stddev[0] < 2:
        return [], []
    # A coarse local paper estimate removes shadows and scanner gradients.
    paper = image.copy()
    paper.thumbnail((80, 100), Image.Resampling.BOX)
    paper = paper.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(1))
    paper = paper.resize(image.size, Image.Resampling.BILINEAR)
    image = ImageChops.subtract(image, paper, offset=255)
    threshold = _threshold(image.histogram())
    mask = image.point(lambda value: 255 if value <= threshold else 0)
    mask, angle = _deskew(mask)
    rotated_width, rotated_height = mask.size
    warnings = [f"Estimated page tilt of {abs(angle)} degrees. Check line boxes."] if angle else []
    rows = _runs((i for i, count in enumerate(_ink_counts(mask, True)) if count >= 1), max(1, h // 800))
    rows = [(a, b) for a, b in rows if b - a >= 2]
    if not rows:
        return [], warnings
    typical_height = median(b - a for a, b in rows)
    merged = []
    for a, b in rows:
        if merged and a - merged[-1][1] <= max(1, typical_height * .15):
            merged[-1][1] = b
        else:
            merged.append([a, b])

    def full_size(box):
        x1, y1, x2, y2 = box
        width, height = original.size
        if angle:
            cos_a, sin_a = math.cos(math.radians(angle)), math.sin(math.radians(angle))
            corners = [(x - rotated_width / 2, y - rotated_height / 2)
                       for x in (x1, x2) for y in (y1, y2)]
            xs = [x * cos_a - y * sin_a + w / 2 for x, y in corners]
            ys = [x * sin_a + y * cos_a + h / 2 for x, y in corners]
            x1, y1, x2, y2 = max(0, min(xs)), max(0, min(ys)), min(w, max(xs)), min(h, max(ys))
        return [math.floor(x1 * width / w), math.floor(y1 * height / h),
                math.ceil(x2 * width / w), math.ceil(y2 * height / h)]

    lines = []
    for y1, y2 in merged:
        crop = mask.crop((0, y1, rotated_width, y2))
        # Retain ink inside the bounding box of each word, including dots.
        word_runs = _runs((i for i, count in enumerate(_ink_counts(crop, False)) if count),
                          max(1, round((y2 - y1) * .22)))
        words = []
        for x1, x2 in word_runs:
            ink = crop.crop((x1, 0, x2, y2 - y1)).getbbox()
            if ink:
                words.append(full_size((x1, y1 + ink[1], x2, y1 + ink[3])))
        if words:
            lines.append(([min(b[0] for b in words), min(b[1] for b in words), max(b[2] for b in words),
                           max(b[3] for b in words)], words))
    return lines, warnings


def _align(transcript, geometries, readings):
    tokens = list(re.finditer(r"\S+", transcript))
    n = len(tokens)
    if not n:
        return [([0, 0], [], 0., "missing transcript") for _ in geometries]
    lines = list(re.finditer(r"[^\r\n]*\S[^\r\n]*", transcript))
    if len(lines) == len(geometries) and not any(readings):
        result = []
        for line in lines:
            a, b = line.span()
            while a < b and transcript[a].isspace():
                a += 1
            while b > a and transcript[b - 1].isspace():
                b -= 1
            result.append(([a, b], [], .55, "matching explicit line breaks"))
        return result

    def span(a, b):
        start = tokens[a].start() if a < n else len(transcript)
        return [start, tokens[b - 1].end() if b > a else start]

    counts = [max(1, len(words)) for _, words in geometries]
    mass = sum(counts)
    # Beam dynamic programming scores whole pages in reading order. Store
    # backpointers so the bounded search never copies a growing path.
    state = {0: (0., None)}
    for i, (count, reading) in enumerate(zip(counts, readings)):
        last = i == len(counts) - 1
        updated = {}
        expected = max(1, len(reading.split()) if reading else round(n * count / mass))
        for previous_end, (cost, previous) in state.items():
            for start in range(previous_end, min(n, previous_end + (2 if reading else 0)) + 1):
                center = min(n, start + expected)
                ends = set(range(max(start, center - 4), min(n, center + 4) + 1))
                if last:
                    ends.add(n)
                if not last:
                    ends.add(start)
                options = []
                for end in ends:
                    a, b = span(start, end)
                    ratio = min(1., abs(end - start - expected) / expected)
                    if reading:
                        sim = SequenceMatcher(None, reading.casefold()[:512],
                                              transcript[a:b].casefold()[:512], autojunk=False).ratio()
                        penalty = (1 - sim) + .15 * ratio
                    else:
                        sim = .5 * (1 - ratio)
                        penalty = ratio
                    options.append((penalty, end, sim))
                options.sort()
                for penalty, end, sim in options:
                    value = cost + penalty + .25 * (start - previous_end)
                    if last:
                        value += .25 * (n - end)
                    if end not in updated or value < updated[end][0]:
                        alternatives = [span(start, other) for _, other, _ in options if other != end][:2]
                        node = (previous, (span(start, end), alternatives, round(sim, 3),
                                           "recognized text agreement" if reading else "estimated word spacing"))
                        updated[end] = (value, node)
        state = dict(sorted(updated.items(), key=lambda pair: pair[1][0])[:12])
    node = min(state.values(), key=lambda item: item[0])[1]
    path = []
    while node:
        node, item = node
        path.append(item)
    return path[::-1]


def analyze_page(image_bytes: bytes, transcript: str, *, recognizer=None) -> dict:
    """Return review candidates in EXIF-oriented pixels and original string offsets."""
    if not isinstance(image_bytes, bytes) or not isinstance(transcript, str):
        raise ValueError("Expected encoded image bytes and a transcript string.")
    if len(image_bytes) > 20 * 1024 ** 2 or len(transcript) > 100_000:
        raise ValueError("Page exceeds the analysis input limit.")
    try:
        with Image.open(BytesIO(image_bytes)) as src:
            if src.format not in {"JPEG", "PNG"} or getattr(src, "n_frames", 1) != 1:
                raise ValueError("Choose a single-page JPEG or PNG.")
            if src.width * src.height > 20_000_000:
                raise ValueError("Page exceeds the 20-megapixel limit.")
            original = ImageOps.exif_transpose(src).convert("RGBA")
            page = Image.new("RGB", original.size, "white")
            page.paste(original, mask=original.getchannel("A"))
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("Could not decode page image.") from exc
    geometries, warnings = _geometry(page)
    if len(geometries) > 200:
        raise ValueError("The page has too many candidate lines. Split or crop it first.")
    if not geometries:
        warnings.append("No legible line candidates detected.")
    if not transcript.strip():
        warnings.append("Supply a transcript for alignment.")
    if recognizer is None and geometries:
        warnings.append("Review layout-based alignment against the image.")
    readings = []
    for box, _ in geometries:
        reading = ""
        if recognizer is not None:
            try:
                candidate = recognizer(page.crop(tuple(box)))
                if not isinstance(candidate, str):
                    raise ValueError("Expected text.")
                reading = candidate.strip()
            except Exception:
                warnings.append(f"Recognition unavailable for line {len(readings) + 1}.")
        readings.append(reading)
    aligned = _align(transcript, geometries, readings) if geometries else []
    lines = []
    for i, ((box, words), (span, alternates, confidence, evidence)) in enumerate(zip(geometries, aligned)):
        issues = []
        if box[0] == 0 or box[1] == 0 or box[2] == page.width or box[3] == page.height:
            issues.append("Ink touches the page edge. Check for clipping.")
        if len(words) != len(transcript[slice(*span)].split()):
            issues.append("Detected word count differs from transcript.")
        if readings[i] and confidence < .7:
            issues.append("Recognition differs from the proposed transcript.")
        lines.append({"warnings": issues, "confirmed": False, "ignored": False, "words": [], "id": f"line-{i + 1:04d}", "box": box, "word_boxes": words,
                      "text": transcript[slice(*span)], "span": span, "alternate_spans": alternates,
                      "recognized_text": readings[i], "confidence": confidence, "evidence": evidence,
                      "needs_review": True})
    unmatched = []
    cursor = 0
    for line in lines:
        a, b = line["span"]
        if transcript[cursor:a].strip():
            unmatched.append([cursor, a])
        cursor = b
    if transcript[cursor:].strip():
        unmatched.append([cursor, len(transcript)])
    if unmatched:
        warnings.append("Some transcript words have no matching line. Review the marked spans.")
    return {"unmatched_spans": unmatched, "version": 1, "revision": 1, "width": page.width, "height": page.height,
            "transcript": transcript, "lines": lines, "warnings": warnings}
