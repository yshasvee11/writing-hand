"""Read the original again at export and composite transparent ink onto a copy."""

import threading
from io import BytesIO

import pypdfium2 as pdfium
from PIL import Image, ImageOps
from pypdf import PdfReader, PdfWriter, Transformation
from pypdf.generic import (
    ArrayObject,
    DecodedStreamObject,
    DictionaryObject,
    FloatObject,
    NameObject,
    TextStringObject,
)
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from .detect import field

PDF_LOCK = threading.Lock()
PAGE_LIMIT = 10


def png(image):
    out = BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


def widget_info(page):
    for ref in page.get("/Annots", []):
        node = ref.get_object()
        if node.get("/Subtype") != "/Widget":
            continue
        parent = node
        name = []
        kind = value = label = None
        flags = 0
        owner = None
        for _ in range(12):
            if "/T" in parent:
                name.insert(0, str(parent["/T"]))
                if owner is None:
                    owner = parent
            kind = kind or parent.get("/FT")
            label = label or parent.get("/TU")
            value = value or parent.get("/V")
            flags = flags or int(parent.get("/Ff", 0))
            if "/Parent" not in parent:
                break
            parent = parent["/Parent"]
        if kind == "/Sig" and value:
            raise ValueError(
                "Signed PDFs cannot be changed here. Use an unsigned copy."
            )
        if (
            not name
            or kind not in ("/Tx", "/Btn")
            or flags & 1
            or (kind == "/Btn" and flags & 98304)
        ):
            continue
        yield (
            ".".join(name),
            str(label or name[-1]),
            node,
            owner,
            kind,
            str(value or ""),
        )


def widgets(page, size):
    W, H = size
    bounds = page.cropbox
    result = []
    for name, label, widget, _, kind, value in widget_info(page):
        x, y, r, b = map(float, widget["/Rect"])
        x, r = [(v - float(bounds.left)) / float(bounds.width) for v in (x, r)]
        y, b = [(float(bounds.top) - v) / float(bounds.height) for v in (b, y)]
        for _ in range(page.rotation // 90):
            x, y, r, b = 1 - b, x, 1 - y, r
        f = field(
            label,
            [W * x, H * y, W * (r - x), H * (b - y)],
            "tick" if kind == "/Btn" else "text",
            widget=name,
            occupied=value not in ("", "/Off"),
            review=True,
        )
        result.append(f)
    return result


def read_pdf(raw):
    reader = PdfReader(BytesIO(raw))
    if reader.is_encrypted:
        raise ValueError("Unlock the PDF before uploading it.")
    if len(reader.pages) > PAGE_LIMIT:
        raise ValueError("Use a document with at most 10 pages.")
    if reader.trailer["/Root"].get("/Perms") or any(
        f.get("/FT") == "/Sig" and f.get("/V")
        for f in (reader.get_fields() or {}).values()
    ):
        raise ValueError("Use an unsigned form.")
    return reader


def pages(raw):
    if raw.lstrip().startswith(b"%PDF"):
        try:
            reader = read_pdf(raw)
            with PDF_LOCK:
                pdf = pdfium.PdfDocument(raw)
                try:
                    pdf.init_forms()
                    for i in range(len(pdf)):
                        page = pdf[i]
                        try:
                            w, h = page.get_size()
                            scale = min(2.8, 1950 / w, 2400 / h)
                            if min(w, h) * scale < 100:
                                raise ValueError("Unsupported page size.")
                            bitmap = page.render(
                                scale=scale, draw_annots=True, may_draw_forms=True
                            )
                            image = bitmap.to_pil().convert("RGB").copy()
                            bitmap.close()
                        finally:
                            page.close()
                        yield image, widgets(reader.pages[i], image.size)
                finally:
                    pdf.close()
        except ValueError:
            raise
        except Exception as exc:
            raise ValueError(
                "Could not open this PDF. Try an unsigned PDF or a page image."
            ) from exc
    else:
        try:
            with Image.open(BytesIO(raw)) as im:
                if (
                    im.format not in ("JPEG", "PNG", "WEBP", "TIFF")
                    or im.width * im.height > 24_000_000
                ):
                    raise ValueError(
                        "Choose a PDF, JPEG, PNG, WebP or TIFF under 24 megapixels per page."
                    )
                if getattr(im, "n_frames", 1) > PAGE_LIMIT:
                    raise ValueError("Use up to 10 pages.")
                for i in range(getattr(im, "n_frames", 1)):
                    im.seek(i)
                    if im.width * im.height > 24_000_000:
                        raise ValueError("Source page exceeds 24 megapixels.")
                    rgba = ImageOps.exif_transpose(im).convert("RGBA")
                    paper = Image.new("RGB", rgba.size, "white")
                    paper.paste(rgba, mask=rgba.getchannel("A"))
                    scale = min(2, 1600 / paper.width, 2200 / paper.height)
                    if scale > 1:
                        paper = paper.resize(
                            tuple(round(s * scale) for s in paper.size),
                            Image.Resampling.LANCZOS,
                        )
                    yield paper, []
        except (Image.DecompressionBombError, OSError) as exc:
            raise ValueError("Could not read the page image.") from exc


def draw_layer(size, entries, background=None):
    w, h = size
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=size)
    if background:
        pdf.drawImage(ImageReader(background), 0, 0, width=w, height=h)
    for entry in entries:
        x, y, r, b = entry["relative"]
        pdf.drawImage(
            ImageReader(entry["ink"]),
            x * w,
            (1 - y - b) * h,
            width=r * w,
            height=b * h,
            mask="auto",
        )
    pdf.showPage()
    pdf.save()
    return PdfReader(BytesIO(buffer.getvalue())).pages[0]


def apply_widget(writer, node, owner, kind, entry, rotation):
    if kind == "/Btn":
        states = node.get("/AP", {}).get("/N", {})
        on = next((key for key in states if key != "/Off"), None)
        if not on:
            raise ValueError("This checkbox lacks an on state.")
        node[NameObject("/AS")] = NameObject(on)
        owner[NameObject("/V")] = NameObject(on)
        return str(on)
    if rotation:
        raise ValueError("Use an upright copy for editable PDF text widgets.")
    x, y, r, b = map(float, node["/Rect"])
    w, h = r - x, b - y
    a, t, d, e = entry["relative"]
    left, top, width, height = entry["widget_bounds"]
    if min(a - left, t - top, left + width - a - d, top + height - t - e) < -0.002:
        raise ValueError("Keep handwriting inside the original PDF field.")
    rel = ((a - left) / width, (t - top) / height, d / width, e / height)
    layer = draw_layer((w, h), [dict(entry, relative=rel)])
    appearance = DecodedStreamObject()
    appearance.set_data(layer.get_contents().get_data())
    appearance.update(
        {
            NameObject("/Type"): NameObject("/XObject"),
            NameObject("/Subtype"): NameObject("/Form"),
            NameObject("/BBox"): ArrayObject([FloatObject(v) for v in (0, 0, w, h)]),
            NameObject("/Resources"): layer["/Resources"].clone(writer),
        }
    )
    # Keep the existing border and background in the new field appearance.
    original = node.get("/AP", {}).get("/N")
    if original is not None:
        original = original.get_object()
    if hasattr(original, "get_data"):
        resources = appearance["/Resources"]
        if "/XObject" not in resources:
            resources[NameObject("/XObject")] = DictionaryObject()
        resources["/XObject"][NameObject("/Original")] = writer._add_object(original)
        appearance.set_data(b"q /Original Do Q\n" + appearance.get_data())
    node[NameObject("/AP")] = DictionaryObject(
        {NameObject("/N"): writer._add_object(appearance)}
    )
    owner[NameObject("/V")] = TextStringObject(entry["value"])
    return entry["value"]


def export(raw, entries, fmt, selected):
    native = raw.lstrip().startswith(b"%PDF")
    writer = PdfWriter()
    if native:
        reader = read_pdf(raw)
        writer.clone_document_from_reader(reader)
    expected = {}
    seen = set()
    for number, (paper, targets) in enumerate(pages(raw)):
        w, h = paper.size
        seen.add(number)
        current = [e for e in entries if e["page"] == number]
        for e in current:
            x, y, a, b = e["box"]
            if not (0 <= x < x + a <= w and 0 <= y < y + b <= h):
                raise ValueError("Move the entry inside the page.")
            iw, ih = e["ink"].size
            scale = min(a / iw, b / ih)
            rw, rh = max(1, round(iw * scale)), max(1, round(ih * scale))
            if rh < max(6, w / 180) and e["kind"] != "tick":
                raise ValueError(
                    "An entry is too small to read. Widen the field or shorten the value."
                )
            top = y + (b - rh) // 2
            e["relative"] = [x / w, top / h, rw / w, rh / h]
            if fmt == "png" and number == selected:
                ink = e["ink"].resize((rw, rh), Image.Resampling.LANCZOS)
                paper.paste(ink, (x, top), ink)
        if fmt == "png":
            if selected == number:
                return png(paper)
            continue
        if not native:
            scale = min(595.28 / w, 841.89 / h)
            writer.add_page(draw_layer((w * scale, h * scale), current, paper))
            continue
        page = writer.pages[number]
        widget_map = {
            name: (node, owner, kind, value)
            for name, _, node, owner, kind, value in widget_info(page)
        }
        for entry in current:
            name = entry.get("widget")
            if not name:
                continue
            if name not in widget_map or name in expected:
                raise ValueError(
                    "This PDF contains shared or ambiguous widget names. Review the original fields."
                )
            node, owner, kind, prior = widget_map[name]
            target = next(t for t in targets if t["widget"] == name)
            if target["protected"] or prior not in ("", "/Off"):
                raise ValueError(
                    "An existing or protected PDF field cannot be overwritten."
                )
            a, b, c, d = target["box"]
            entry["widget_bounds"] = [a / w, b / h, c / w, d / h]
            expected[name] = apply_widget(
                writer, node, owner, kind, entry, page.rotation
            )
        static = [e for e in current if not e.get("widget")]
        if static:
            box = page.cropbox
            a, b = float(box.width), float(box.height)
            size = (b, a) if page.rotation % 180 else (a, b)
            overlay = draw_layer(size, static)
            dx, dy = {0: (0, 0), 90: (a, 0), 180: (a, b), 270: (0, b)}[page.rotation]
            transform = (
                Transformation()
                .rotate(page.rotation)
                .translate(dx + float(box.left), dy + float(box.bottom))
            )
            page.merge_transformed_page(overlay, transform)
    if fmt == "png" or any(e["page"] not in seen for e in entries):
        raise ValueError("Unknown page.")
    if expected:
        writer.set_need_appearances_writer(False)
    writer.add_metadata({"/Producer": "Writing Hand · synthetic handwriting overlay"})
    output = BytesIO()
    writer.write(output)
    result = PdfReader(BytesIO(output.getvalue()))
    actual = result.get_fields() or {}
    for name, value in expected.items():
        if str(actual.get(name, {}).get("/V", "")) != value:
            raise ValueError("PDF field verification failed. Use PNG for this page.")
    for page in result.pages:
        for name, _, node, _, _, value in widget_info(page):
            if name in expected and (
                value != expected[name] or not node.get("/AP", {}).get("/N")
            ):
                raise ValueError(
                    "The PDF has duplicate or unverified field appearances."
                )
    return output.getvalue()
