"""Pure, revisioned review operations on an analyzed page."""

import re
from copy import deepcopy


class RevisionConflict(ValueError):
    """The requested edits target an older version of this page."""


def _check_revision(page, revision):
    if type(revision) is not int or revision != page["revision"]:
        raise RevisionConflict("The page has changed. Reload it before editing.")


def _box(value, width, height):
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 4
        or any(type(v) is not int for v in value)
    ):
        raise ValueError("Supply four integer page coordinates.")
    l, t, r, b = value
    if not (0 <= l < r <= width and 0 <= t < b <= height):
        raise ValueError("The box must lie within the page.")
    return list(value)


def _contains(outer, inner):
    return (
        outer[0] <= inner[0] < inner[2] <= outer[2]
        and outer[1] <= inner[1] < inner[3] <= outer[3]
    )


def _span(value, transcript):
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 2
        or any(type(v) is not int for v in value)
    ):
        raise ValueError("Supply two integer transcript offsets.")
    a, b = value
    if not 0 <= a < b <= len(transcript):
        raise ValueError("The transcript span lies outside the page text.")
    return [a, b]


def _index(lines, target):
    if type(target) is int and 0 <= target < len(lines):
        return target
    if isinstance(target, str):
        for i, line in enumerate(lines):
            if line["id"] == target:
                return i
    raise ValueError("Unknown line.")


def _edit(line, change, page, window):
    if "box" in change:
        line["box"] = _box(change["box"], page["width"], page["height"])
    transcript = page["transcript"]
    if "span" in change:
        a, b = _span(change["span"], transcript)
        if "text" in change and change["text"] != transcript[a:b]:
            raise ValueError("The text differs from the selected transcript span.")
        line.update(span=[a, b], text=transcript[a:b])
    elif "text" in change:
        text = change["text"]
        if not isinstance(text, str) or not text.strip():
            raise ValueError("Supply nonempty text or ignore the line.")
        matches = list(re.finditer(re.escape(text), transcript[window[0] : window[1]]))
        if len(matches) != 1:
            raise ValueError("Specify a transcript span for ambiguous or missing text.")
        line.update(
            text=text,
            span=[window[0] + matches[0].start(), window[0] + matches[0].end()],
        )
    line.update(
        warnings=[],
        words=[],
        word_boxes=[],
        confirmed=False,
        ignored=False,
        needs_review=True,
        confidence=0.0,
        alternate_spans=[],
        evidence="manual",
    )
    return line


def _confirm(line, words, page):
    if line.get("ignored"):
        raise ValueError("Restore the ignored line before confirming its words.")
    if not isinstance(words, list) or not words:
        raise ValueError("Supply confirmed word labels and boxes.")
    expected = line["text"].split()
    if not all(isinstance(w, dict) and isinstance(w.get("word"), str) for w in words):
        raise ValueError("Each word needs a label and box.")
    if [w["word"] for w in words] != expected:
        raise ValueError("Confirmed word labels must match this line in reading order.")
    approved = []
    for word in words:
        box = _box(word.get("box"), page["width"], page["height"])
        if not _contains(line["box"], box) or (
            approved and box[0] < approved[-1]["box"][2]
        ):
            raise ValueError(
                "Word boxes must be inside the line and ordered left to right without overlap."
            )
        approved.append({"word": word["word"], "box": box})
    line.update(
        words=approved,
        word_boxes=[w["box"] for w in approved],
        confirmed=True,
        needs_review=False,
    )


def _split(line, change):
    parts = change.get("parts")
    if parts is None:
        y, offset = change.get("boundary"), change.get("offset")
        l, t, r, b = line["box"]
        a, end = line["span"]
        if (
            type(y) is not int
            or not t < y < b
            or type(offset) is not int
            or not a < offset < end
        ):
            raise ValueError(
                "Supply a split boundary inside the line and transcript span."
            )
        parts = [
            {"box": [l, t, r, y], "span": [a, offset]},
            {"box": [l, y, r, b], "span": [offset, end]},
        ]
    if (
        not isinstance(parts, list)
        or len(parts) != 2
        or not all(
            isinstance(p, dict) and "box" in p and ("text" in p or "span" in p)
            for p in parts
        )
    ):
        raise ValueError("A split requires two boxes and their corresponding spans.")
    return parts


def _validate_order(lines):
    previous = None
    for line in lines:
        if line.get("ignored"):
            continue
        if previous:
            if line["span"][0] < previous["span"][1]:
                raise ValueError(
                    "Transcript spans must stay in reading order without overlap."
                )
            if (line["box"][1] + line["box"][3]) < (
                previous["box"][1] + previous["box"][3]
            ):
                raise ValueError("Line boxes must stay in reading order.")
        previous = line


def apply_corrections(analysis, expected_revision, operations):
    """Return an updated deep copy. A rejected batch preserves the entire input."""
    _check_revision(analysis, expected_revision)
    if not isinstance(operations, list) or not 1 <= len(operations) <= 500:
        raise ValueError("Submit between one and 500 review operations.")
    page = deepcopy(analysis)
    lines = page["lines"]
    next_id = page.get("next_review_id", 1)

    def new_id():
        nonlocal next_id
        name = f"review-{next_id}"
        next_id += 1
        return name

    for change in operations:
        if not isinstance(change, dict) or "op" not in change:
            raise ValueError("Invalid review operation.")
        op = change.get("op")
        if op == "add":
            if "box" not in change or not ("text" in change or "span" in change):
                raise ValueError("A new line requires a box and text span.")
            line = _edit(
                {"id": new_id(), "recognized_text": ""},
                change,
                page,
                [0, len(page["transcript"])],
            )
            position = next(
                (
                    i
                    for i, existing in enumerate(lines)
                    if existing["box"][1] > line["box"][1]
                ),
                len(lines),
            )
            lines.insert(position, line)
            continue
        i = _index(lines, change.get("line"))
        line = lines[i]
        if op == "edit":
            if not {"text", "box", "span"}.intersection(change):
                raise ValueError("Select a box, text, or span to edit.")
            _edit(line, change, page, [0, len(page["transcript"])])
        elif op == "ignore":
            line.update(ignored=True, confirmed=False, needs_review=False, words=[])
        elif op == "delete":
            lines.pop(i)
        elif op == "confirm":
            _confirm(line, change.get("words"), page)
        elif op == "split":
            children = []
            for part in _split(line, change):
                child = _edit(
                    {"id": new_id(), "recognized_text": ""}, part, page, line["span"]
                )
                if not _contains(line["box"], child["box"]):
                    raise ValueError("Split boxes must lie inside the original line.")
                children.append(child)
            if (
                children[0]["box"][3] > children[1]["box"][1]
                or children[0]["span"][1] > children[1]["span"][0]
            ):
                raise ValueError("Split parts must be ordered and disjoint.")
            lines[i : i + 1] = children
        elif op == "merge":
            count = change.get("count", 2)
            if type(count) is not int or count < 2 or i + count > len(lines):
                raise ValueError("Merge requires consecutive lines.")
            group = lines[i : i + count]
            if any(g.get("ignored") for g in group):
                raise ValueError("Restore ignored lines before merging.")
            boxes = list(zip(*(g["box"] for g in group)))
            merged = {
                "box": [min(boxes[0]), min(boxes[1]), max(boxes[2]), max(boxes[3])],
                "span": change.get("span", [group[0]["span"][0], group[-1]["span"][1]]),
            }
            if "text" in change:
                merged["text"] = change["text"]
            lines[i : i + count] = [_edit(line, merged, page, merged["span"])]
        else:
            raise ValueError("Unknown review operation.")
    _validate_order(lines)
    page.update(revision=expected_revision + 1, next_review_id=next_id)
    return page


def export_confirmed_words(image, analysis, expected_revision):
    """Return existing enrollment regions in EXIF-oriented source coordinates."""
    _check_revision(analysis, expected_revision)
    if image is not None and image.size != (analysis["width"], analysis["height"]):
        raise ValueError("Page dimensions differ from the reviewed image.")
    return [
        deepcopy(word)
        for line in analysis["lines"]
        if line.get("confirmed") and not line.get("ignored")
        for word in line["words"]
    ]
