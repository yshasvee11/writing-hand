"""Stable line identities, references and portable checkpoints."""

import base64
import hashlib
import json
from collections import Counter
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageFilter, ImageStat

from writing_hand.references import _coverage, _features, _fit_line, labeled_reference


def digest(data):
    return hashlib.sha256(data).hexdigest()


def confidence(raw):
    with Image.open(BytesIO(raw)) as src:
        gray = src.convert("L")
    gray.thumbnail((768, 64))
    box = gray.point(lambda v: 255 if v < 170 else 0).getbbox()
    if not box or gray.width < 2 * gray.height:
        return -1
    clipped = any(
        (box[0] == 0, box[1] == 0, box[2] == gray.width, box[3] == gray.height)
    )
    sharp = ImageStat.Stat(gray.filter(ImageFilter.FIND_EDGES)).stddev[0]
    return min(1, sharp / 65) - 0.5 * clipped


def references_for(rows, samples, references, coherent):
    originals = dict(references)
    pool = []
    if coherent:
        for text, raw in references:
            score = confidence(raw)
            if score > 0:
                pool.append((text, raw, score, _features(text)))
    anchor = None
    for index, row in enumerate(rows):
        text = row["text"]
        if not text.strip():
            anchor = None
            yield "", None, False
        elif text in originals:
            yield text, originals[text], True
        elif not pool:
            yield (*labeled_reference(text, samples, references), False)
        else:
            if anchor is None:
                paragraph = []
                for part in rows[index:]:
                    if not part["text"]:
                        break
                    paragraph.append(part["text"])
                features = _features(" ".join(paragraph))
                anchor = max(
                    pool, key=lambda p: _coverage(*features, *p[3]) + 0.4 * p[2]
                )
            target = _features(text)
            ref = max(
                pool,
                key=lambda p: (
                    _coverage(*target, *p[3]) + 0.3 * p[2] + 0.35 * (p is anchor)
                ),
            )
            yield ref[0], _fit_line(ref[1]), False


def identify(rows):
    counts = Counter()
    for row in rows:
        text = row["text"]
        counts[text] += 1
        row["id"] = digest(json.dumps([text, counts[text]]).encode())[:24]


def read_checkpoint(item):
    data = json.loads(Path(item["checkpoint"]).read_text(encoding="utf8"))
    winner, *others = data["candidates"]
    raw = base64.b64decode(winner.pop("image"), validate=True)
    if data["key"] != item["key"] or digest(raw) != data["digest"]:
        raise ValueError("Invalid saved line.")
    with Image.open(BytesIO(raw)) as im:
        im.verify()
    return raw, dict(winner, alternatives=others, seconds=data["seconds"])
