import json
import sqlite3
import uuid
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

from .layout import measure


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
            CREATE TABLE IF NOT EXISTS sheets(
                id TEXT PRIMARY KEY, profile TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                essay TEXT NOT NULL, geometry TEXT NOT NULL, scan BLOB, atlas BLOB,
                added INTEGER DEFAULT(unixepoch()));
            CREATE TABLE IF NOT EXISTS examples(
                sheet TEXT NOT NULL REFERENCES sheets(id) ON DELETE CASCADE,
                kind TEXT NOT NULL, label TEXT NOT NULL, image BLOB NOT NULL);
            CREATE INDEX IF NOT EXISTS examples_sheet ON examples(sheet);
            CREATE TABLE IF NOT EXISTS saved_ink(
                profile TEXT NOT NULL REFERENCES profiles(id) ON DELETE CASCADE,
                key TEXT NOT NULL, image BLOB NOT NULL, info TEXT NOT NULL, digest TEXT NOT NULL,
                PRIMARY KEY(profile,key));
            CREATE TABLE IF NOT EXISTS documents(
                profile TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
                content TEXT NOT NULL);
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


def sheets(db, profile):
    return db.execute(
        "SELECT * FROM sheets WHERE profile=? ORDER BY rowid", (profile,)
    ).fetchall()


def rebuild(db, profile):
    """Maintain the existing word and line tables for older clients and the CLI."""
    pages = sheets(db, profile)
    if not pages:
        raise ValueError("Keep one sheet or delete the entire writer profile.")
    for table in ("samples", "atlases", "reference_lines", "saved_ink", "documents"):
        db.execute(f"DELETE FROM {table} WHERE profile=?", (profile,))
    db.execute(
        "UPDATE profiles SET essay=? WHERE id=?",
        ("\n\n".join(page["essay"] for page in pages), profile),
    )
    number = 0
    for page in pages:
        if page["atlas"]:
            db.execute(
                "INSERT OR REPLACE INTO atlases VALUES (?,?)", (profile, page["atlas"])
            )
        for kind, label, image in db.execute(
            "SELECT kind,label,image FROM examples WHERE sheet=? ORDER BY rowid",
            (page["id"],),
        ):
            if kind == "word":
                db.execute(
                    "INSERT OR REPLACE INTO samples VALUES (?,?,?)",
                    (profile, label, image),
                )
            else:
                db.execute(
                    "INSERT INTO reference_lines VALUES (?,?,?,?)",
                    (profile, number, label, image),
                )
                number += 1


def import_legacy(db, profile):
    old = db.execute("SELECT essay FROM profiles WHERE id=?", (profile,)).fetchone()
    if not old:
        raise ValueError("This writer no longer exists.")
    if not sheets(db, profile):
        key = uuid.uuid4().hex
        db.execute(
            """INSERT INTO sheets(id,profile,essay,geometry,atlas)
                     VALUES (?,?,?,?,(SELECT image FROM atlases WHERE profile=?))""",
            (key, profile, old[0], '{"stats":{},"lines":[]}', profile),
        )
        db.execute(
            "INSERT INTO examples SELECT ?, 'word', token,image FROM samples WHERE profile=?",
            (key, profile),
        )
        db.execute(
            "INSERT INTO examples SELECT ?, 'line', transcript,image FROM reference_lines WHERE profile=?",
            (key, profile),
        )


def sheet_options(form):
    roles = json.loads(form.get("roles", "{}"))
    if not isinstance(roles, dict):
        raise ValueError("Invalid line roles.")  # noqa: TRY004 - invalid form data
    return {
        "append": form.get("append"),
        "roles": roles,
        "retain": form.get("retain") == "yes",
    }


def enroll(
    path,
    name,
    essay,
    upload,
    regions,
    atlas=None,
    *,
    draft=None,
    reviewed_lines=(),
    append=None,
    roles=None,
    retain=False,
):
    try:
        with Image.open(upload) as source:
            if (
                source.format not in {"JPEG", "PNG"}
                or source.width * source.height > 20_000_000
            ):
                raise ValueError("Choose a JPEG or PNG page under 20 megapixels.")
            orientation = source.getexif().get(274, 1)
            page = ImageOps.exif_transpose(source).convert("RGBA")
            paper = Image.new("RGB", page.size, "white")
            paper.paste(page, mask=page.getchannel("A"))
    except (OSError, Image.DecompressionBombError, UnidentifiedImageError) as exc:
        raise ValueError("The handwriting image could not be read.") from exc
    if not isinstance(regions, list) or not 1 <= len(regions) <= 150:
        raise ValueError("Select between 1 and 150 word samples.")
    profile = append or uuid.uuid4().hex
    key = uuid.uuid4().hex
    geometry = measure(paper, reviewed_lines, roles or {})
    geometry["orientation"] = orientation
    geometry["words"] = [r.get("box") for r in regions if isinstance(r, dict)]
    scan = None
    if retain:
        preview = paper.copy()
        preview.thumbnail((1600, 2200))
        buf = BytesIO()
        preview.save(buf, "JPEG", quality=93)
        scan = buf.getvalue()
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
        if append:
            import_legacy(db, profile)
        else:
            db.execute("INSERT INTO profiles VALUES (?,?,?)", (profile, name, essay))
        db.execute(
            "INSERT INTO sheets(id,profile,essay,geometry,scan,atlas) VALUES(?,?,?,?,?,?)",
            (key, profile, essay, json.dumps(geometry), scan, atlas),
        )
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
                "INSERT INTO examples VALUES (?,?,?,?)",
                (key, "word", token, blob.getvalue()),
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
                "INSERT INTO examples VALUES (?,?,?,?)",
                (key, "line", line["text"], buffer.getvalue()),
            )
        rebuild(db, profile)
    return profile


def make_pages(content, samples, *, strip=False):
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

    page = (
        Image.new("RGB", (min(66000, len(content) * 1080 + 200), 64), "white")
        if strip
        else new_page()
    )
    y = 0 if strip else 80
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
            if not strip and x + width > 1160:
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
    if strip:
        pages = [page.crop((80, 0, x - 14, 64))]
    return pages, sorted(missing)
