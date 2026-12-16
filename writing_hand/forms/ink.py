"""Render form entries as separate transparent layers without saving the prompts."""

import io
import os
import random

from PIL import Image, ImageDraw, ImageFont, ImageOps

from writing_hand import layout
from writing_hand.documents import Document
from writing_hand.glyph_renderer import derive_atlas, render_page
from writing_hand.handwriting_store import connect


def letters(atlas, value, randomizer):
    glyphs = {c: render_page(atlas, c, strip=True)[0] for c in set(value) if c != " "}
    tokens = []
    for ch in value:
        if ch == " ":
            tokens.append((None, randomizer.randint(14, 19), 0))
            continue
        glyph = glyphs[ch]
        w = round(glyph.width * randomizer.uniform(0.97, 1.04))
        h = round(glyph.height * randomizer.uniform(0.97, 1.03))
        resized = glyph.resize((max(1, w), h), Image.Resampling.LANCZOS)
        tokens.append(
            (resized, w + randomizer.randint(0, 2), 64 - h + randomizer.randint(-1, 1))
        )
    line = Image.new("L", (sum(t[1] for t in tokens), 68), 255)
    x = 0
    for image, advance, y in tokens:
        if image:
            line.paste(image, (x, y))
        x += advance
    return line


def render_entry(data, db_path, neural_pages):
    text = data["value"]
    engine = data.get("engine")
    rng = random.Random(data.get("seed", 0))
    reading = None
    if data.get("kind") == "tick":
        gray = Image.new("L", (90, 90), 255)
        ImageDraw.Draw(gray).line(
            [(8, 44), (32, rng.randint(69, 76)), (80, 10)],
            fill=0,
            width=8,
            joint="curve",
        )
        engine = "check mark"
    elif engine == "print":
        font = ImageFont.load_default(size=54)
        gray = Image.new("L", (round(font.getlength(text)) + 18, 95), 255)
        ImageDraw.Draw(gray).text((5, 3), text, font=font, fill=0)
    else:
        profile = data.get("profile")
        if not profile:
            raise ValueError("Choose a writer first or explicitly select printed text.")
        with connect(db_path) as db:
            samples = dict(
                db.execute(
                    "SELECT token,image FROM samples WHERE profile=?", (profile,)
                )
            )
            refs = list(
                db.execute(
                    "SELECT transcript,image FROM reference_lines WHERE profile=?",
                    (profile,),
                )
            )
            variations = db.execute(
                "SELECT e.image FROM examples e JOIN sheets s ON s.id=e.sheet WHERE s.profile=? AND e.kind='word' AND e.label=? ORDER BY e.rowid",
                (profile, text),
            ).fetchall()
            atlas = db.execute(
                "SELECT image FROM atlases WHERE profile=?", (profile,)
            ).fetchone()
        if not samples:
            raise ValueError("Unknown writer. Enroll a writer first.")
        if engine == "neural":
            command = os.getenv("WRITING_HAND_DIFFBRUSH_COMMAND") or os.getenv(
                "WRITING_HAND_SESSION_COMMAND"
            )
            if not command or len(text) > 61:
                raise ValueError(
                    "Neural entries need DiffBrush and at most 61 supported characters."
                )
            style = layout.settings([], {})
            doc = Document(None, None, {}, layout.plan(text, style), [])
            if data.get("seed"):
                doc.form["retry"] = doc.rows[0]["id"]
            neural_pages(
                command,
                text,
                samples,
                "png",
                quality=True,
                reference_lines=refs,
                doc=doc,
                style=style,
            )
            gray = Image.open(io.BytesIO(doc.images[0])).convert("L")
            reading = doc.info.get(0, {}).get("reading")
        elif engine == "personal":
            if text in samples:
                sample = (
                    variations[data.get("seed", 0) % len(variations)][0]
                    if variations
                    else samples[text]
                )
                gray = Image.open(io.BytesIO(sample)).convert("L")
                engine = "enrolled word"
            elif text in dict(refs):
                gray = Image.open(io.BytesIO(dict(refs)[text])).convert("L")
                engine = "confirmed line"
            else:
                gray = letters(atlas[0] if atlas else derive_atlas(samples), text, rng)
                engine = (
                    "calibration"
                    if atlas
                    else "derived letters · verify each character"
                )
        else:
            raise ValueError("Choose a handwriting method.")
    alpha = ImageOps.invert(gray).point(
        lambda x: 0 if x < 24 else min(255, round(x * 1.18))
    )
    bbox = alpha.getbbox()
    if not bbox:
        raise ValueError("Blank output. Regenerate the entry.")
    alpha = alpha.crop(bbox)
    if alpha.width > 6000:
        alpha.thumbnail((6000, 150))
    result = Image.new("RGBA", alpha.size, (27, 58, 139, 255))
    result.putalpha(alpha)
    return result, engine, reading
