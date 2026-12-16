"""Offline writer-calibrated block handwriting. The sheet uses fixed, labeled cells."""
from io import BytesIO
from math import ceil
from string import ascii_letters, digits, punctuation

from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError

ALPHABET = ascii_letters + digits + punctuation
COLUMNS = 10
CELL = 100
ROWS = ceil(len(ALPHABET) / COLUMNS)
HEADER = 70
SIZE = (CELL * COLUMNS, HEADER + CELL * ROWS)
ATLAS_SIZE = (CELL * COLUMNS, CELL * ROWS)
PAPER = (1240, 1754)
MARGIN = 75
LINE_HEIGHT = 66


def _png(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _origin(index):
    return index % COLUMNS * CELL, index // COLUMNS * CELL


def template_png():
    image = Image.new("RGB", SIZE, "white")
    draw = ImageDraw.Draw(image)
    draw.text((12, 6), "Writing Hand | Calibration sheet", fill="black", font=ImageFont.load_default(size=23))
    draw.text((12, 39), "Use dark ink inside each cell, below the label. Keep the entire sheet aligned and uncropped.", fill="black")
    for index, char in enumerate(ALPHABET):
        x, row = _origin(index)
        y = HEADER + row
        draw.rectangle((x, y, x + CELL - 1, y + CELL - 1), outline="#b0b0b0")
        draw.text((x + 4, y + 1), char, fill="#404040", font=ImageFont.load_default(size=18))
    return _png(image)


def extract_atlas(image_bytes: bytes) -> bytes:
    try:
        with Image.open(BytesIO(image_bytes)) as source:
            if source.width * source.height > 20_000_000:
                raise ValueError("The sheet exceeds the 20 megapixel limit.")
            sheet = ImageOps.exif_transpose(source).convert("L")
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("Upload a valid calibration sheet image.") from exc
    if abs(sheet.width / sheet.height - SIZE[0] / SIZE[1]) > 0.025:
        raise ValueError("Upload the entire upright calibration sheet, including its heading.")
    sheet = sheet.resize(SIZE, Image.Resampling.LANCZOS)
    atlas = Image.new("L", ATLAS_SIZE, "white")
    found = 0
    for index in range(len(ALPHABET)):
        x, y = _origin(index)
        patch = sheet.crop((x + 4, HEADER + y + 24, x + 96, HEADER + y + 96))
        mask = patch.point(lambda value: 255 if value < 145 else 0)
        if sum(mask.histogram()[1:]) < 5:
            continue
        atlas.paste(ImageOps.invert(mask), (x + 4, y + 24))
        found += 1
    if not found:
        raise ValueError("No dark handwriting found below the cell labels.")
    return _png(atlas)


def render_page(atlas_bytes: bytes, text: str, *, strip=False) -> list[Image.Image]:
    if not text.strip() or len(text) > 20000:
        raise ValueError("Enter between 1 and 20,000 characters.")
    text = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    with Image.open(BytesIO(atlas_bytes)) as source:
        if source.size != ATLAS_SIZE:
            raise ValueError("Invalid handwriting atlas.")
        atlas = source.convert("L")
    glyphs = {}
    missing = []
    for char in dict.fromkeys(text):
        if char in " \n":
            continue
        if char in ALPHABET:
            x, y = _origin(ALPHABET.index(char))
            cell = atlas.crop((x, y, x + CELL, y + CELL))
            box = ImageOps.invert(cell).getbbox()
            if box:
                # Trim horizontal whitespace only to preserve pen height and baseline.
                glyph = cell.crop((box[0], 22, box[2], 98))
                glyph.thumbnail((60, 53), Image.Resampling.LANCZOS)
                glyphs[char] = glyph
                continue
        missing.append(char)
    if missing:
        raise ValueError("Missing handwritten glyphs: " + " ".join(missing))

    if strip:
        width = sum(16 if char==" " else glyphs[char].width+4 for char in text)
        line = Image.new("L",(width,58),255)
        x = 0
        for char in text:
            if char in glyphs:
                line.paste(glyphs[char],(x,0))
                x += glyphs[char].width+4
            else:
                x += 16
        return [line]

    def new_page():
        page = Image.new("L", PAPER, "white")
        ImageDraw.Draw(page).text((MARGIN, PAPER[1] - 45), "Synthetic handwriting | Writing Hand",
                                  fill="black", font=ImageFont.load_default(size=18))
        return page

    pages = [new_page()]
    x, y = MARGIN, MARGIN
    for index, char in enumerate(text):
        width = 16 if char in " \n" else glyphs[char].width + 4
        wrap = x + width > PAPER[0] - MARGIN
        if char in glyphs and x > MARGIN and index and text[index - 1] in " \n":
            end = index
            word_width = 0
            while end < len(text) and text[end] in glyphs:
                word_width += glyphs[text[end]].width + 4
                end += 1
            wrap |= x + word_width > PAPER[0] - MARGIN
        if char == "\n" or wrap:
            x, y = MARGIN, y + LINE_HEIGHT
            if y + LINE_HEIGHT > PAPER[1] - MARGIN:
                if len(pages) >= 20:
                    raise ValueError("Render up to 20 pages at a time.")
                pages.append(new_page())
                y = MARGIN
        if char == "\n":
            continue
        if char in glyphs:
            pages[-1].paste(glyphs[char], (x, y))
        x += width
    return pages


def derive_atlas(samples: dict[str, bytes]) -> bytes:
    """Extract glyphs only where ink columns separate into one region per character."""
    atlas = Image.new("L", ATLAS_SIZE, 255)
    captured = set()
    for word, raw in samples.items():
        if any(char not in ALPHABET for char in word):
            continue
        with Image.open(BytesIO(raw)) as source:
            ink = source.convert("L").point(lambda p: 255 if p < 145 else 0)
        bounds = ink.getbbox()
        if bounds is None:
            continue
        ink = ink.crop(bounds)
        columns = ink.getprojection()[0]
        starts = [i for i, value in enumerate(columns) if value and (i == 0 or not columns[i - 1])]
        ends = [i + 1 for i, value in enumerate(columns) if value and (i == len(columns) - 1 or not columns[i + 1])]
        if len(starts) != len(word):
            continue
        for char, start, end in zip(word, starts, ends):
            if char in captured:
                continue
            glyph = ImageOps.invert(ink.crop((start, 0, end, ink.height)))
            factor = min(60 / glyph.height, 82 / glyph.width)
            glyph = glyph.resize((max(1, round(glyph.width * factor)), max(1, round(glyph.height * factor))),
                                 Image.Resampling.LANCZOS)
            x, y = _origin(ALPHABET.index(char))
            atlas.paste(glyph, (x + 5, y + 87 - glyph.height))
            captured.add(char)
    if not captured:
        raise ValueError("No separable letters found. Use a filled calibration sheet for connected handwriting.")
    return _png(atlas)
