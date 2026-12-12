import sqlite3
import uuid
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError


@contextmanager
def connect(path):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    try:
        with db:
            yield db
    finally:
        db.close()


def initialize(path):
    with connect(path) as db:
        db.executescript("""
            CREATE TABLE IF NOT EXISTS profiles(
                id TEXT PRIMARY KEY, name TEXT NOT NULL, essay TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS atlases(
                profile TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE, image BLOB NOT NULL);
            CREATE TABLE IF NOT EXISTS reference_lines(
                profile TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                line_number INTEGER NOT NULL, transcript TEXT NOT NULL, image BLOB NOT NULL,
                PRIMARY KEY(profile,line_number));
            CREATE TABLE IF NOT EXISTS samples(
                profile TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                token TEXT NOT NULL, image BLOB NOT NULL, PRIMARY KEY(profile,token));
        """)


def enroll(
    path, name, essay, upload, regions, atlas=None, *, draft=None, reviewed_lines=()
):
    try:
        with Image.open(upload) as source:
            if (
                source.format not in {"JPEG", "PNG"}
                or source.width * source.height > 20_000_000
            ):
                raise ValueError("Choose a JPEG or PNG page under 20 megapixels.")
            page = ImageOps.exif_transpose(source).convert("RGBA")
            paper = Image.new("RGB", page.size, "white")
            paper.paste(page, mask=page.getchannel("A"))
    except (OSError, Image.DecompressionBombError, UnidentifiedImageError) as exc:
        raise ValueError("The handwriting image could not be read.") from exc
    if not isinstance(regions, list) or not 1 <= len(regions) <= 150:
        raise ValueError("Select between 1 and 150 word samples.")
    profile = uuid.uuid4().hex
    words = set(essay.split())
    with connect(path) as db:
        if draft is not None:
            removed = db.execute(
                "DELETE FROM enrollment_drafts WHERE id=? AND revision=?", draft
            ).rowcount
            if removed != 1:
                raise ValueError(
                    "The review changed. Reload the current revision before saving."
                )
        db.execute("INSERT INTO profiles VALUES (?,?,?)", (profile, name, essay))
        if atlas is not None:
            db.execute("INSERT INTO atlases VALUES (?,?)", (profile, atlas))
        for region in regions:
            if not isinstance(region, dict):
                raise ValueError("Invalid selection.")  # noqa: TRY004 - invalid form data
            token, box = region.get("word"), region.get("box")
            if not isinstance(token, str) or token not in words or len(token) > 100:
                raise ValueError(
                    "Each word label must match a whole token in the typed essay."
                )
            if (
                not isinstance(box, list)
                or len(box) != 4
                or any(type(n) is not int for n in box)
            ):
                raise ValueError("Invalid crop coordinates.")
            l, t, r, b = box
            if not (0 <= l < r <= paper.width and 0 <= t < b <= paper.height):
                raise ValueError("Selection lies outside the image.")
            crop = paper.crop(box)
            crop.thumbnail((800, 160))
            if ImageOps.grayscale(crop).getextrema()[0] >= 245:
                raise ValueError("A selected sample is blank.")
            blob = BytesIO()
            crop.save(blob, format="PNG")
            db.execute(
                "INSERT OR REPLACE INTO samples VALUES (?,?,?)",
                (profile, token, blob.getvalue()),
            )
        for number, line in enumerate(reviewed_lines):
            if (
                not line.get("confirmed")
                or line.get("ignored")
                or len(line["text"].split()) < 2
            ):
                continue
            # Extract from the oriented original so interword spacing and baseline survive.
            left, top, right, bottom = line["box"]
            if (
                not 0 <= left < right <= paper.width
                or not 0 <= top < bottom <= paper.height
            ):
                raise ValueError("Reviewed reference line lies outside the page.")
            line_image = paper.crop((left, top, right, bottom)).convert("L")
            line_image.thumbnail((2048, 192), Image.Resampling.LANCZOS)
            buffer = BytesIO()
            line_image.save(buffer, format="PNG")
            db.execute(
                "INSERT INTO reference_lines VALUES (?,?,?,?)",
                (profile, number, line["text"], buffer.getvalue()),
            )
    return profile


def make_pages(content, samples):
    if not content.strip() or len(content) > 4000:
        raise ValueError("Enter 1 to 4,000 characters.")
    if any((ord(c) < 32 and c not in "\r\n\t") or ord(c) > 126 for c in content):
        raise ValueError("The sample renderer supports printable English ASCII text.")
    font = ImageFont.load_default(size=31)
    pages = []

    def new_page():
        if len(pages) >= 8:
            raise ValueError(
                "This passage exceeds eight pages. Split it into smaller documents."
            )
        img = Image.new("RGB", (1240, 1754), "white")
        ImageDraw.Draw(img).text(
            (80, 1685),
            f"Synthetic handwriting  /  {len(pages) + 1}",
            fill="#60605b",
            font=ImageFont.load_default(size=18),
        )
        pages.append(img)
        return img

    page = new_page()
    y = 80
    missing = set()
    for line in content.splitlines():
        if y > 1580:
            page = new_page()
            y = 80
        x = 80
        for word in line.split():
            if word in samples:
                with Image.open(BytesIO(samples[word])) as src:
                    ink = src.convert("RGB")
                ink = ink.resize(
                    (max(1, min(1080, round(ink.width * 46 / ink.height))), 46),
                    Image.Resampling.LANCZOS,
                )
                width = ink.width
            else:
                missing.add(word)
                width = round(font.getlength(word))
                if width > 1080:
                    raise ValueError(
                        "A word exceeds the page width. Add a break before exporting."
                    )
            if x + width > 1160:
                x = 80
                y += 66
            if y > 1580:
                page = new_page()
                y = 80
            if word in samples:
                page.paste(ink, (x, y))
            else:
                ImageDraw.Draw(page).text((x, y + 5), word, font=font, fill="#222222")
            x += width + 14
        y += 66
    return pages, sorted(missing)
