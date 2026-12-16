"""Page-local OCR, ruled grids, tick targets and underline detection."""

import re
import threading
from functools import lru_cache

import cv2
import numpy as np
from rapidocr_onnxruntime import RapidOCR

from .matching import METHODS, canonical, category, norm, protected

OCR_LOCK = threading.Lock()


@lru_cache(maxsize=1)
def engine():
    return RapidOCR(intra_op_num_threads=3, inter_op_num_threads=1)


def recognize(image):
    with OCR_LOCK:
        result, _ = engine()(image, use_cls=False, return_word_box=True)
    words = []
    for record in result or []:
        points, text, confidence = record[:3]
        a, b, w, h = cv2.boundingRect(np.asarray(points, dtype=np.float32))
        words.append(
            {
                "text": text,
                "x": a + w / 2,
                "y": b + h / 2,
                "box": [a, b, w, h],
                "score": float(confidence),
                "chars": record[3] if len(record) > 3 else [],
            }
        )
    return words


def group(items, dimension):
    groups = []
    for item in sorted(items, key=lambda i: i[dimension]):
        if (
            not groups
            or abs(groups[-1][0][dimension] - item[dimension])
            > min(groups[-1][0]["box"][3], item["box"][3]) * 0.45
        ):
            groups.append([])
        groups[-1].append(item)
    return [sorted(row, key=lambda i: i["x"]) for row in groups]


def line_text(words):
    return "\n".join(" ".join(i["text"] for i in row) for row in group(words, "y"))


def ocr_text(image):
    return line_text(recognize(cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)))


def contained(box, word):
    x, y, w, h = box
    return x <= word["x"] < x + w and y <= word["y"] < y + h


def overlaps(a, b):
    x, y, w, h = a
    l, t, r, d = b
    return max(0, min(x + w, l + r) - max(x, l)) * max(
        0, min(y + h, t + d) - max(y, t)
    ) > 0.35 * min(w * h, r * d)


def field(label, box, kind="text", **extra):
    return {
        "label": label,
        "box": list(map(int, box)),
        "kind": kind,
        "protected": protected(label),
        **extra,
    }


def analyze(image, page_number, widgets=()):
    rgb = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)
    height, width = rgb.shape[:2]
    gray = cv2.cvtColor(rgb, cv2.COLOR_BGR2GRAY)
    # Deskew the analysis copy only. All delivered marks use original page coordinates.
    inverse = None
    if not widgets:
        segments = cv2.HoughLinesP(
            cv2.Canny(gray, 70, 180),
            1,
            np.pi / 720,
            threshold=max(48, width // 9),
            minLineLength=width * 0.25,
            maxLineGap=8,
        )
        angles = [
            np.degrees(np.arctan2(y1 - y0, x1 - x0))
            for x0, y0, x1, y1 in (
                segments.reshape(-1, 4) if segments is not None else []
            )
            if abs(y1 - y0) < abs(x1 - x0) * 0.24
        ]
        if len(angles) >= 4 and 0.65 < abs(np.median(angles)) < 12:
            matrix = cv2.getRotationMatrix2D(
                (width / 2, height / 2), float(np.median(angles)), 1
            )
            inverse = cv2.invertAffineTransform(matrix)
            rgb = cv2.warpAffine(
                rgb, matrix, (width, height), borderValue=(255, 255, 255)
            )
            gray = cv2.cvtColor(rgb, cv2.COLOR_BGR2GRAY)
    fg = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY_INV, 41, 13
    )
    horiz = cv2.morphologyEx(
        fg, cv2.MORPH_OPEN, np.ones((1, max(28, width // 32)), np.uint8)
    )
    vert = cv2.morphologyEx(
        fg, cv2.MORPH_OPEN, np.ones((max(24, min(width, height) // 36), 1), np.uint8)
    )
    lines = horiz | vert
    clean = rgb.copy()
    clean[cv2.dilate(lines, np.ones((3, 3), np.uint8)) > 0] = 255
    words = recognize(clean)
    fields = list(widgets)
    instructions = [
        w["text"]
        for w in words
        if re.search(
            r"(?i)tick|attach|please|declara|signat|eligib|certify|instruction|required|mandatory|office use",
            w["text"],
        )
    ]
    cells = []

    def add(f):
        x, y, w, h = f["box"]
        if x < 0 or y < 0 or w < 5 or h < 5 or x + w > width or y + h > height:
            return
        if not any(overlaps(f["box"], other["box"]) for other in fields):
            fields.append(f)

    # Hole contours exclude table outlines and allow independent tables on one page.
    contours, tree = cv2.findContours(lines, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    for i, c in enumerate(contours):
        if tree[0][i][3] < 0:
            continue
        x, y, w, h = cv2.boundingRect(c)
        if (
            w < width * 0.022
            or h < max(16, width * 0.011)
            or h > height * 0.27
            or cv2.contourArea(c) < 0.82 * w * h
        ):
            continue
        box = [x, y, w, h]
        inside = [word for word in words if contained(box, word)]
        label = " ".join(t["text"] for t in inside)
        pad = max(3, round(min(w, h) * 0.095))
        ink = np.count_nonzero(fg[y + pad : y + h - pad, x + pad : x + w - pad])
        cells.append(
            {
                "x": x + w / 2,
                "y": y + h / 2,
                "box": box,
                "label": label,
                "occupied": bool(label or ink > max(10, w * h * 0.004)),
                "table": int(tree[0][i][3]),
            }
        )
    for table in sorted({c["table"] for c in cells}):
        rows = group([c for c in cells if c["table"] == table], "y")
        header = rows[0]
        has_headers = len(rows) > 1 and sum(bool(c["label"]) for c in header) >= max(
            2, len(header) * 0.55
        )
        # Payment columns are recognized by meaning and geometry, never fixed coordinates.
        payment = any(canonical(c["label"]) == "transaction" for c in header)
        looks_like_pairs = any(
            row[0]["label"] and not row[1]["occupied"] for row in rows if len(row) >= 2
        )
        if (
            not payment
            and looks_like_pairs
            and any(
                canonical(row[0]["label"])
                in {
                    "name",
                    "branch",
                    "gender",
                    "phone",
                    "email",
                    "address",
                    "semester",
                    "dob",
                }
                for row in rows
            )
        ):
            has_headers = False
        previous = ""
        for number, row in enumerate(rows):
            if number == 0 and has_headers:
                continue
            kind = category(" ".join(c["label"] for c in row)) or previous
            previous = kind
            row_id = f"{page_number}-{table}-{number}"
            occupied = (
                any(c["occupied"] for j, c in enumerate(row) if j >= 2)
                if payment
                else False
            )
            for j, c in enumerate(row):
                if c["occupied"]:
                    continue
                x, y, w, h = c["box"]
                pad = max(3, int(h * 0.09))
                box = [x + pad, y + pad, w - 2 * pad, h - 2 * pad]
                if has_headers:
                    col = min(header, key=lambda d: abs(d["x"] - c["x"]))
                    label = col["label"]
                    if (
                        payment
                        and j + 1 < len(header)
                        and canonical(header[j + 1]["label"]) == "transaction"
                        and "amount" in norm(label + header[j - 1]["label"])
                    ):
                        label = "Amount paid"
                    if payment:
                        key = canonical(label)
                        if key not in ("amount", "date", "transaction"):
                            continue
                        label = {
                            "amount": "Amount paid",
                            "date": "Payment date",
                            "transaction": "Transaction ID",
                        }[key]
                    add(
                        field(
                            label or f"Column {j + 1}",
                            box,
                            row=row_id,
                            category=kind if payment else "",
                            section=(kind.title() + " " if payment else "")
                            + f"Row {number}",
                            occupied=occupied,
                            review=True,
                        )
                    )
                elif j and row[j - 1]["label"]:
                    add(field(row[j - 1]["label"], box))
                elif len(row) == 1:
                    labels = [
                        t for t in words if t["x"] < x and abs(t["y"] - c["y"]) < h / 2
                    ]
                    if labels:
                        add(
                            field(
                                max(labels, key=lambda t: t["x"])["text"],
                                box,
                                review=True,
                            )
                        )
    # Empty short squares outside tables.
    for contour in cv2.findContours(fg, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[0]:
        x, y, w, h = cv2.boundingRect(contour)
        if not (
            max(12, width * 0.008) <= w <= width * 0.035
            and 0.85 < w / h < 1.16
            and cv2.contourArea(contour) > 0.78 * w * h
        ):
            continue
        pad = max(2, int(w * 0.21))
        if np.count_nonzero(fg[y + pad : y + h - pad, x + pad : x + w - pad]) > 2:
            continue
        nearby = [
            t
            for t in words
            if abs(t["y"] - y - h / 2) < h and x + w * 0.4 < t["box"][0] < x + w * 4
        ]
        if nearby:
            add(
                field(
                    min(nearby, key=lambda t: t["x"])["text"],
                    [x, y, w, h],
                    "tick",
                    review=True,
                )
            )
    for contour in cv2.findContours(horiz, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[
        0
    ]:
        x, y, w, h = cv2.boundingRect(contour)
        if (
            not width * 0.06 < w < width * 0.82
            or h > width * 0.013
            or any(overlaps([x, y - 5, w, 10], cell["box"]) for cell in cells)
        ):
            continue
        labels = [
            t
            for t in words
            if x - width * 0.35 < t["x"] < x
            and y - width * 0.035 < t["y"] < y + 6
            and t["box"][0] + t["box"][2] < x + 10
        ]
        if not labels:
            continue
        label = max(labels, key=lambda t: t["x"])
        size = max(20, int(label["box"][3] * 1.2))
        if (
            not any(contained([x, y - size, w, size], t) for t in words)
            and np.count_nonzero(fg[max(0, y - size) : y - 3, x + 4 : x + w - 4])
            < w * size * 0.008
        ):
            add(
                field(
                    label["text"].rstrip(" :"),
                    [x + 3, y - size, w - 6, size - 2],
                    review=True,
                )
            )
    for word in words:
        text = word["text"]
        x, y, w, h = word["box"]
        if re.search(r"(?i)(payment\s*(mode|method)|mode\s*of\s*payment)", text):
            for method in METHODS:
                match = re.search(
                    re.escape(method).replace(r"\ ", r"\s*"), text, re.IGNORECASE
                )
                if not match:
                    continue
                chars = word["chars"]
                at = (match.start() + match.end()) / 2
                if chars and len(chars) >= len(text.replace(" ", "")) * 0.9:
                    idx = (
                        int(at)
                        if len(chars) == len(text)
                        else len(text[: int(at)].replace(" ", ""))
                    )
                    center = int(
                        np.mean(np.array(chars[min(idx, len(chars) - 1)])[:, 0])
                    )
                else:
                    center = int(x + w * at / len(text))
                size = max(12, int(0.7 * h))
                add(
                    field(
                        method,
                        [center - size // 2, y - size // 2, size, size],
                        "tick",
                        section="Payment mode",
                        review=True,
                    )
                )
        if (
            text.rstrip().endswith(":")
            and len(text) < 45
            and not protected(text)
            and not re.search(r"(?i)payment|details|section", text)
        ):
            left = x + w + 6
            stop = min(
                [
                    t["box"][0]
                    for t in words
                    if t["x"] > left and abs(t["y"] - word["y"]) < h * 0.55
                ]
                + [width - 20]
            )
            gap = min(stop - left - 5, int(width * 0.4))
            if gap > width * 0.11 and not any(contained(c["box"], word) for c in cells):
                add(field(text.rstrip(" :"), [left, y, gap, h], review=True))
    fields.sort(key=lambda f: (round(f["box"][1] / 12), f["box"][0]))
    if len(fields) > 200:
        raise ValueError("More than 200 targets on a page. Split or crop the document.")
    for i, f in enumerate(fields):
        if f["kind"] == "text":
            x, y, w, h = f["box"]
            new_h = max(10, min(round(h * 0.71), round(width * 0.024)))
            margin = min(round(w * 0.05), round(width * 0.006))
            f["box"] = [x + margin, y + (h - new_h) // 2, w - 2 * margin, new_h]
        if inverse is not None:
            x, y, w, h = f["box"]
            center = inverse @ np.array([x + w / 2, y + h / 2, 1])
            # Make a conservative interior rectangle for horizontal handwriting.
            if f["kind"] != "tick":
                w = max(10, min(w, round(h * 0.52 / abs(inverse[1, 0]))))
                h = max(9, round(h - 0.6 * w * abs(inverse[1, 0])))
            f["box"] = [
                max(0, min(width - w, round(center[0] - w / 2))),
                max(0, min(height - h, round(center[1] - h / 2))),
                w,
                h,
            ]
            f["review"] = True
        f.update(page=page_number, id=f"p{page_number}f{i}")
    return {"fields": fields, "instructions": instructions, "text": line_text(words)}
