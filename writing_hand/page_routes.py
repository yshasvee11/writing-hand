import base64
import json
import re
from io import BytesIO

from flask import abort, jsonify, request, send_file
from PIL import Image, ImageDraw

from . import layout
from .handwriting_store import connect, rebuild


def measurements(db, profile):
    data = db.execute(
        "SELECT id,geometry,scan IS NOT NULL AS retained FROM sheets WHERE profile=? ORDER BY rowid",
        (profile,),
    ).fetchall()
    return [
        dict(
            id=row["id"], retained=bool(row["retained"]), **json.loads(row["geometry"])
        )
        for row in data
    ]


def register_pages(app, path, exports):
    @app.get("/profiles/<profile>/pages")
    def list_pages(profile):
        with connect(path) as db:
            if not db.execute(
                "SELECT 1 FROM profiles WHERE id=?", (profile,)
            ).fetchone():
                abort(404)
            pages = measurements(db, profile)
            doc = db.execute(
                "SELECT content FROM documents WHERE profile=?", (profile,)
            ).fetchone()
        from .passage import digest

        version = digest(json.dumps([page["id"] for page in pages]).encode())
        return jsonify(
            version=version,
            pages=pages,
            settings=layout.settings(pages, {}),
            document=json.loads(doc[0])["form"] if doc else None,
        )

    @app.get("/profiles/<profile>/pages/<key>")
    def overlay(profile, key):
        with connect(path) as db:
            row = db.execute(
                "SELECT geometry,scan FROM sheets WHERE profile=? AND id=?",
                (profile, key),
            ).fetchone()
        if not row:
            abort(404)
        geo = json.loads(row["geometry"])
        w, h = geo.get("size", (layout.W, layout.H))
        ratio = min(1, 1240 / w, 1754 / h)
        size = (max(1, round(w * ratio)), max(1, round(h * ratio)))
        image = Image.new("RGB", size, "white")
        if row["scan"]:
            with Image.open(BytesIO(row["scan"])) as scan:
                image = scan.resize(size)
        draw = ImageDraw.Draw(image)
        if request.args.get("guides", "yes") == "yes":
            for line in geo["lines"]:
                box = [round(v * ratio) for v in line["box"]]
                draw.rectangle(box, outline="#0a8376", width=2)
                y = round(line["baseline"] * ratio)
                draw.line((box[0], y, box[2], y), fill="#b0471d", width=2)
            for box in geo.get("words", []):
                draw.rectangle([round(v * ratio) for v in box], outline="#5669cb")
        raw = BytesIO()
        image.save(raw, "PNG")
        raw.seek(0)
        return send_file(raw, mimetype="image/png")

    @app.post("/profiles/<profile>/pages/<key>/delete")
    def remove_sheet(profile, key):
        with connect(path) as db:
            if not db.execute(
                "DELETE FROM sheets WHERE id=? AND profile=?", (key, profile)
            ).rowcount:
                abort(404)
            rebuild(db, profile)
        exports.forget(profile)
        return "", 204

    @app.post("/profiles/<profile>/clear")
    def clear_document(profile):
        exports.forget(profile)
        with connect(path) as db:
            db.execute("DELETE FROM saved_ink WHERE profile=?", (profile,))
            db.execute("DELETE FROM documents WHERE profile=?", (profile,))
        return "", 204


def preview(doc, style, missing):
    def encoded(page):
        image = page.copy()
        image.thumbnail((960, 1358))
        out = BytesIO()
        image.save(out, "PNG")
        return base64.b64encode(out.getvalue()).decode()

    result = {"lines": [], "printed": sorted(missing), "style": style}
    for personal, key in [(False, "grid"), (True, "personal")]:
        pages, placements = layout.compose(
            doc.rows, doc.images, dict(style, personal=personal)
        )
        result[key] = [encoded(page) for page in pages]
        result[key + "_boxes"] = placements
        if personal == style["personal"]:
            doc.save(placements)
    for i, row in enumerate(doc.rows):
        raw = doc.images[i]
        if not raw:
            continue
        info = doc.info.get(i, {})
        with Image.open(BytesIO(raw)) as image:
            crop = encoded(image)
        reading = info.get("reading")
        critical = bool(re.search(r"\d|[A-Z][a-z]+ [A-Z][a-z]+", row["text"]))
        result["lines"].append(
            dict(
                row,
                number=i + 1,
                image=crop,
                info=info,
                critical=critical,
                mismatch=reading is not None and reading != row["text"],
            )
        )
    return json.dumps(result).encode(), "preview", None, len(missing)
