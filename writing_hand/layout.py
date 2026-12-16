"""Portable page measurements and compositor. Only Pillow is needed in Colab."""

import itertools
import math
import re
import textwrap
from io import BytesIO
from statistics import median

from PIL import Image, ImageDraw, ImageOps

W, H = 1240, 1754
FOOT = 1650
DEFAULT = {
    "left": 80,
    "right": 80,
    "top": 80,
    "pitch": 70,
    "height": 44,
    "indent": 0,
    "paragraph": 0,
    "edge": 0,
    "rhythm": 0,
    "advance": 22,
    "gap": 14,
    "color": "#242332",
}


def clamp(x, low, high):
    return max(low, min(high, x))


def quantile(hist, ratio):
    cutoff = sum(hist) * ratio
    total = 0
    for i, n in enumerate(hist):
        total += n
        if total >= cutoff:
            return i
    return len(hist) - 1


def baseline(gray):
    """Median lower-body position across ink-bearing vertical strips."""
    mask = gray.point(lambda x: 255 if x < 180 else 0)
    stride = max(1, gray.height // 5)
    intervals = [
        mask.crop((x, 0, x + stride, gray.height)).getbbox()
        for x in range(0, gray.width, stride)
    ]
    bottoms = [b[3] for b in intervals if b]
    return round(median(bottoms)) if bottoms else round(gray.height * 0.8)


def measure(paper, lines, roles):
    sx, sy = W / paper.width, H / paper.height
    rows, colors = [], []
    for line in lines:
        if not line.get("confirmed") or line.get("ignored"):
            continue
        box = line["box"]
        x, y, r, b = box
        if not (0 <= x < r <= paper.width and 0 <= y < b <= paper.height):
            raise ValueError("Line outside the source sheet.")
        crop = paper.crop(box)
        crop.thumbnail((1200, 160))
        gray = crop.convert("L")
        mask = gray.point(lambda v: 255 if v < 175 else 0)
        bounds = mask.getbbox()
        if not bounds:
            continue
        colors.append(
            [quantile(channel.histogram(mask), 0.25) for channel in crop.split()]
        )
        role = roles.get(str(line.get("id")), "body")
        if role not in ("body", "start", "heading", "list"):
            raise ValueError("Unknown line role.")
        base = y + baseline(gray) * (b - y) / crop.height
        rows.append(
            {
                "box": box,
                "baseline": round(base, 2),
                "role": role,
                "words": [w["box"] for w in line.get("words", [])],
                "letters": len(line["text"].strip()),
                "span": line.get("span"),
                "confidence": line.get("confidence"),
                "evidence": line.get("evidence"),
            }
        )
    rows.sort(key=lambda a: a["baseline"])
    stats = {}
    body = [a for a in rows if a["role"] in ("body", "start")]
    if colors:
        stats["color"] = "#" + "".join(f"{round(median(c)):02x}" for c in zip(*colors))
    if len(body) >= 2:
        starts = [a["box"][0] * sx for a in body if a["role"] == "body"]
        left = median(starts or [a["box"][0] * sx for a in body])
        widths = sorted(a["box"][2] * sx for a in body)
        heights = [(a["box"][3] - a["box"][1]) * sy for a in body]
        stats.update(
            left=left,
            right=W - widths[int(0.85 * (len(widths) - 1) + 0.5)],
            top=rows[0]["box"][1] * sy,
            height=median(heights),
        )
        indents = [a["box"][0] * sx - left for a in body if a["role"] == "start"]
        if starts and indents:
            stats["indent"] = median(indents)
        if len(starts) >= 3:
            stats["edge"] = median(abs(x - left) for x in starts)
        widths = [
            (a["box"][2] - a["box"][0]) * sx / a["letters"]
            for a in body
            if a["letters"]
        ]
        if widths:
            stats["advance"] = median(widths)
        gaps = [
            (v[0] - u[2]) * sx
            for a in body
            for u, v in zip(a["words"], a["words"][1:])
            if v[0] > u[2]
        ]
        if gaps:
            stats["gap"] = median(gaps)
        spaces = [
            (v["baseline"] - u["baseline"]) * sy
            for u, v in itertools.pairwise(body)
            if v["role"] == "body" and v["baseline"] > u["baseline"]
        ]
        if spaces:
            pitch = median(spaces)
            stats["pitch"] = pitch
            if len(spaces) >= 3:
                stats["rhythm"] = median(abs(g - pitch) for g in spaces)
            transitions = [
                (v["baseline"] - u["baseline"]) * sy - pitch
                for u, v in itertools.pairwise(body)
                if v["role"] == "start"
            ]
            if transitions:
                stats["paragraph"] = median(transitions)
    return {"size": list(paper.size), "lines": rows, "stats": stats}


LIMITS = {
    "left": (32, 300),
    "right": (32, 300),
    "top": (40, 550),
    "pitch": (42, 130),
    "height": (25, 80),
    "indent": (0, 180),
    "paragraph": (0, 100),
    "edge": (0, 18),
    "rhythm": (0, 12),
    "advance": (9, 45),
    "gap": (5, 40),
}


def settings(measurements, form):
    stats = [m["stats"] for m in measurements]
    style = DEFAULT.copy()
    measured = []
    for key, bounds in LIMITS.items():
        values = [s[key] for s in stats if key in s]
        if values:
            measured.append(key)
        value = form.get(key) or (median(values) if values else style[key])
        style[key] = (
            round(clamp(int(float(value)), *bounds))
            if math.isfinite(float(value))
            else DEFAULT[key]
        )
    inks = [s["color"] for s in stats if s.get("color")]
    if inks:
        measured.append("color")
        style["color"] = "#" + "".join(
            f"{round(median(int(c[i : i + 2], 16) for c in inks)):02x}"
            for i in (1, 3, 5)
        )
    if form.get("color"):
        if not re.fullmatch("#[0-9a-fA-F]{6}", form["color"]):
            raise ValueError("Invalid ink color.")
        style["color"] = form["color"]
    if sum(int(style["color"][k : k + 2], 16) for k in (1, 3, 5)) > 540:
        raise ValueError("Choose darker ink for legibility.")
    style.update(
        measured=measured,
        ruled=form.get("paper") == "ruled",
        personal=form.get("layout") == "personal",
        flow=form.get("flow") == "yes",
    )
    return style


def plan(text, style):
    """Partition the normalized source into ordered spans including separators."""
    source = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    rows, offset = [], 0
    for block in source.split("\n"):
        start = not rows or not rows[-1]["text"]
        if style["flow"] and style["personal"] and block.strip():
            parts = []
            current = ""
            for word in block.split():
                if len(word) > 61:
                    raise ValueError(
                        "A token exceeds the neural limit. Add a break before rendering."
                    )
                candidate = (current + " " + word).strip()
                space = (
                    W
                    - style["left"]
                    - style["right"]
                    - (style["indent"] if start and not parts else 0)
                )
                units = sum(
                    style["gap"] / style["advance"]
                    if c == " "
                    else 0.55
                    if c in "il!.,'"
                    else 1.32
                    if c in "WMwm"
                    else 1
                    for c in candidate
                )
                if current and (
                    len(candidate) > 61 or units * style["advance"] > space
                ):
                    parts.append(current)
                    current = word
                else:
                    current = candidate
            parts.append(current)
        else:
            parts = textwrap.wrap(block, width=61, break_on_hyphens=False) or [""]
        cursor = 0
        for i, part in enumerate(parts):
            if style["flow"] and style["personal"] and part:
                match = re.search(
                    r"\s+".join(map(re.escape, part.split())), block[cursor:]
                )
                if not match:
                    raise ValueError("Could not align approved text.")
                end = cursor + match.end()
                part = block[cursor + match.start() : end]
                if len(part) > 61:
                    raise ValueError("Too many spaces for this line. Use fixed breaks.")
            else:
                end = block.index(part, cursor) + len(part)
            rows.append(
                {
                    "text": part,
                    "start": start and i == 0,
                    "span": [offset + cursor, offset + end],
                }
            )
            cursor = end
        offset += len(block) + 1
        rows[-1]["span"][1] = min(len(source), offset)
        rows[-1]["hard_break"] = offset <= len(source)
    if len(rows) > 96:
        raise ValueError(
            "This passage exceeds 96 lines. Split it into smaller documents."
        )
    return rows


def prepare(raw):
    with Image.open(BytesIO(raw)) as im:
        if im.width * im.height > 4_000_000:
            raise ValueError("Worker image exceeds the allowed size.")
        gray = im.convert("L")
    # Remove the background, including faint scan texture, without thresholding dark strokes.
    white = max(220, quantile(gray.histogram(), 0.9) - 6)
    dark = quantile(gray.histogram(), 0.015)
    contrast = max(95, white - min(150, dark))
    alpha = gray.point(lambda x: clamp(round((white - x) * 255 / contrast), 0, 255))
    bounds = alpha.point(lambda v: 255 if v > 12 else 0).getbbox()
    if not bounds:
        raise ValueError(
            "A line contains no visible ink. Regenerate it or use the original grid."
        )
    alpha = alpha.crop(bounds)
    return alpha, gray.height


def paragraph_masks(rows, images, style):
    """Share one scale across normalized line canvases, including short endings."""
    group = []
    for i, raw in enumerate([*images, None]):
        if group and (not raw or rows[i].get("start")):
            ratio = style["height"] / median(a.height / h for _, a, h in group)
            available = W - style["left"] - style["right"]
            for idx, alpha, h in group:
                space = (
                    available
                    - 2 * style["edge"]
                    - (style["indent"] if rows[idx].get("start") else 0)
                )
                ratio = min(
                    ratio,
                    space * h / alpha.width,
                    (style["height"] * 1.20) * h / alpha.height,
                )
            if median(a.height * ratio / h for _, a, h in group) < 22:
                raise ValueError(
                    f"Paragraph at line {group[0][0] + 1} overflows. Enable natural flow, reduce margins or insert a break."
                )
            for idx, alpha, h in group:
                size = (
                    max(1, round(alpha.width * ratio / h)),
                    max(1, round(alpha.height * ratio / h)),
                )
                yield idx, alpha.resize(size, Image.Resampling.LANCZOS)
            group = []
        if raw:
            alpha, h = prepare(raw)
            group.append((i, alpha, h))


def compose(rows, images, style, grid_size=22):
    """One shared layout path for PNG, PDF, previews and portable notebooks."""
    pages, placements = [], []
    personal = style["personal"]
    masks = iter(paragraph_masks(rows, images, style)) if personal else None
    base, bottom, drift, step = 0, 0, 0, 0
    pitch = style["pitch"]

    def new_page():
        if len(pages) >= 20:
            raise ValueError("Split the passage into smaller documents.")
        page = Image.new("RGB", (W, H), "white")
        draw = ImageDraw.Draw(page)
        if personal and style["ruled"]:
            for y in range(style["top"] + style["height"], FOOT, pitch):
                draw.line((26, y, W - 26, y), fill="#c9d9ec")
        draw.text(
            (80, 1685), f"Synthetic handwriting / page {len(pages) + 1}", fill="#434343"
        )
        pages.append(page)

    for index, (row, raw) in enumerate(zip(rows, images, strict=True)):
        if not personal:
            if index % grid_size == 0:
                new_page()
            if raw:
                with Image.open(BytesIO(raw)) as im:
                    if im.width * im.height > 4_000_000:
                        raise ValueError("Worker image exceeds the allowed size.")
                    ink = im.convert("RGB")
                ink.thumbnail((1080, 64))
                pos = (80, 80 + (index % grid_size) * 70)
                pages[-1].paste(ink, pos)
                placements.append(
                    {
                        "line": index + 1,
                        "page": len(pages),
                        "box": [*pos, pos[0] + ink.width, pos[1] + ink.height],
                    }
                )
            continue
        if not raw:
            if pages and (
                index == 0 or not images[index - 1] or not style["paragraph"]
            ):
                base += pitch
            continue
        _, alpha = next(masks)
        first = row.get("start", False)
        # Slowly varying offsets, bounded by the writer's observed deviations.
        drift = 0.55 * drift + 0.65 * style["edge"] * math.sin(index * 1.71)
        step = 0.5 * step + 0.7 * style["rhythm"] * math.sin(index * 2.23)
        x = round(style["left"] + drift + (style["indent"] if first else 0))
        available = W - style["right"] - x
        if alpha.width > available:
            if available / alpha.width < 0.64:
                raise ValueError(
                    f"Line {index + 1} overflows. Enable natural flow, reduce size or insert a break."
                )
            alpha.thumbnail((available, alpha.height), Image.Resampling.LANCZOS)
        foot = baseline(ImageOps.invert(alpha))
        origin = style["top"] + style["height"]
        y = (
            base
            + pitch
            + (style["paragraph"] if first else 0)
            + (0 if style["ruled"] else round(step))
        )
        y = max(y, bottom + foot + 5)
        if style["ruled"]:
            y = origin + math.ceil((y - origin) / pitch) * pitch
        # Keep the opening pair together when the next line is a continuation.
        reserve = 0
        if first and index + 1 < len(rows) and rows[index + 1]["text"]:
            reserve = max(pitch, style["height"] + 5)
        if not pages or y - foot + alpha.height + reserve > FOOT:
            new_page()
            y = origin
        base = y
        top = y - foot
        bottom = top + alpha.height
        pages[-1].paste(style["color"], (x, top, x + alpha.width, bottom), alpha)
        placements.append(
            {
                "line": index + 1,
                "page": len(pages),
                "box": [x, top, x + alpha.width, bottom],
                "baseline": y,
            }
        )
    if not pages:
        raise ValueError("No handwriting to compose.")
    return pages, placements
