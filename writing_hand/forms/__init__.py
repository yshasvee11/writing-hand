"""Local form studio. Document and receipt bytes are processed per request."""

import base64
import hashlib
import hmac
import json
import os
from io import BytesIO

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
from flask import jsonify, render_template, request, send_file
from PIL import Image
from pypdf import PdfReader

from writing_hand.handwriting_store import connect

from .detect import analyze, ocr_text
from .document import export, pages, png
from .ink import render_entry
from .matching import match, protected


def encode(raw):
    return base64.b64encode(raw).decode("ascii")


def file_data(file):
    if not file:
        raise ValueError("Choose a document.")
    raw = file.read()
    if not raw or len(raw) > 24 * 1024 * 1024:
        raise ValueError("Choose a nonempty document under 24 MB.")
    return raw


def evidence_text(raw):
    texts = []
    if raw.lstrip().startswith(b"%PDF"):
        reader = PdfReader(BytesIO(raw))
        if reader.is_encrypted or len(reader.pages) > 10:
            raise ValueError("Use unlocked receipts with up to ten pages.")
        texts = [p.extract_text() or "" for p in reader.pages]
        if all(len(t.strip()) > 25 for t in texts):
            return texts
    return [ocr_text(im) for im, _ in pages(raw)]


def valid(data):
    if (
        not isinstance(data, dict)
        or not isinstance(data.get("label"), str)
        or not isinstance(data.get("value"), str)
    ):
        raise ValueError("Invalid entry.")  # noqa: TRY004 - invalid form data
    if data.get("protected") or data.get("occupied") or protected(data["label"]):
        raise ValueError("Keep declarations, approvals and existing entries unchanged.")
    if not 1 <= len(data["value"].strip()) <= 180 or not data["value"].isprintable():
        raise ValueError("Use a single line of up to 180 characters.")


def vault_key(passphrase, salt):
    if not isinstance(passphrase, str) or not 10 <= len(passphrase) <= 256:
        raise ValueError("Use a passphrase of 10–256 characters.")
    key = Scrypt(salt=salt, length=32, n=2**15, r=8, p=1).derive(passphrase.encode())
    return Fernet(base64.urlsafe_b64encode(key))


def register_forms(app, db_path, csrf, neural_pages):
    with connect(db_path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS form_profiles(
                     profile TEXT PRIMARY KEY REFERENCES profiles(id) ON DELETE CASCADE,
                     salt BLOB NOT NULL, details BLOB NOT NULL)""")

    def sign(entry):
        payload = json.dumps(
            [
                entry.get(k)
                for k in (
                    "value",
                    "label",
                    "kind",
                    "image",
                    "widget",
                    "page",
                    "document",
                    "verify",
                )
            ]
        )
        return hmac.new(csrf.encode(), payload.encode(), hashlib.sha256).hexdigest()

    @app.get("/forms")
    def form_studio():
        with connect(db_path) as db:
            profiles = db.execute(
                "SELECT id,name FROM profiles ORDER BY name"
            ).fetchall()
        return render_template(
            "forms.html",
            csrf=csrf,
            profiles=profiles,
            neural=bool(
                os.getenv("WRITING_HAND_DIFFBRUSH_COMMAND")
                or os.getenv("WRITING_HAND_SESSION_COMMAND")
            ),
        )

    @app.post("/forms/analyze")
    def detect():
        raw = file_data(request.files.get("form"))
        result = []
        total = 0
        for number, (image, widgets) in enumerate(pages(raw)):
            total += image.width * image.height
            if total > 46_000_000:
                raise ValueError("Split large scans into smaller documents.")
            working = image.copy()
            working.thumbnail((1750, 2300))
            sx, sy = image.width / working.width, image.height / working.height
            for w in widgets:
                w["box"] = [round(v / s) for v, s in zip(w["box"], [sx, sy, sx, sy])]
            analysis = analyze(working, number, widgets)
            for f in analysis["fields"]:
                f["box"] = [round(v * s) for v, s in zip(f["box"], [sx, sy, sx, sy])]
            result.append(
                dict(
                    analysis,
                    image=encode(png(working)),
                    width=image.width,
                    height=image.height,
                )
            )
        if not result:
            raise ValueError("No pages found.")
        return jsonify(pages=result, document=hashlib.sha256(raw).hexdigest())

    @app.post("/forms/evidence")
    def evidence():
        documents = []
        files = request.files.getlist("support")
        if not 1 <= len(files) <= 12:
            raise ValueError("Choose one to twelve supporting documents.")
        for i, file in enumerate(files, 1):
            try:
                texts = evidence_text(file_data(file))
            except Exception as exc:
                raise ValueError(
                    f"Could not read attachment {i}. Try an unlocked document or paste the text."
                ) from exc
            for number, text in enumerate(texts, 1):
                documents.append([f"File {i} · page {number}", text[:12000]])
        return jsonify(documents=documents)

    @app.post("/forms/match")
    def match_info():
        data = request.get_json()
        fields = data.get("fields", [])
        documents = data.get("documents", [])
        notes = data.get("notes", "")
        if (
            len(fields) > 500
            or len(notes) > 16000
            or sum(len(t) for _, t in documents) > 80000
        ):
            raise ValueError(
                "Split the form or supporting information into smaller sections."
            )
        return jsonify(match(fields, notes, documents, data.get("payments")))

    @app.post("/forms/ink")
    def ink():
        entry = request.get_json()
        valid(entry)
        image, method, reading = render_entry(entry, db_path, neural_pages)
        entry["image"] = encode(png(image))
        entry["verify"] = method == "neural" and reading != entry["value"]
        return jsonify(
            image=entry["image"],
            signature=sign(entry),
            method=method,
            verify=entry["verify"],
            reading=reading,
            width=image.width,
            height=image.height,
        )

    @app.post("/forms/export")
    def completed_form():
        if request.form.get("approved") != "yes":
            raise ValueError("Review the entries before exporting.")
        raw = file_data(request.files.get("form"))
        digest = hashlib.sha256(raw).hexdigest()
        fmt = request.form.get("format")
        entries = json.loads(file_data(request.files.get("entries")))
        if (
            not isinstance(entries, list)
            or not 1 <= len(entries) <= 500
            or fmt not in ("pdf", "png")
        ):
            raise ValueError("Prepare at least one entry and choose PDF or PNG.")
        for entry in entries:
            valid(entry)
            if digest != entry.get("document") or not hmac.compare_digest(
                sign(entry), entry.get("signature", "")
            ):
                raise ValueError(
                    "The document or handwriting changed. Refresh the preview."
                )
            if entry.get("verify") and entry.get("verified") is not True:
                raise ValueError("Check each uncertain neural entry before exporting.")
            box = entry.get("box", [])
            if (
                len(box) != 4
                or any(type(n) is not int for n in box)
                or type(entry.get("page")) is not int
            ):
                raise ValueError("Invalid field placement.")
            entry["ink"] = Image.open(
                BytesIO(base64.b64decode(entry.pop("image"), validate=True))
            ).convert("RGBA")
        output = export(raw, entries, fmt, int(request.form.get("page", "0")))
        return send_file(
            BytesIO(output),
            as_attachment=True,
            download_name="writing-hand-form." + fmt,
            mimetype="application/pdf" if fmt == "pdf" else "image/png",
        )

    @app.post("/forms/profile/<profile>")
    def details(profile):
        data = request.get_json()
        op = data.get("action")
        with connect(db_path) as db:
            if not db.execute(
                "SELECT 1 FROM profiles WHERE id=?", (profile,)
            ).fetchone():
                raise ValueError("Select an existing writer.")
            saved = db.execute(
                "SELECT salt,details FROM form_profiles WHERE profile=?", (profile,)
            ).fetchone()
            if op == "delete":
                db.execute("DELETE FROM form_profiles WHERE profile=?", (profile,))
                return jsonify(ok=True)
            if saved:
                try:
                    text = (
                        vault_key(data.get("password"), saved[0])
                        .decrypt(saved[1])
                        .decode()
                    )
                except InvalidToken as exc:
                    raise ValueError(
                        "Incorrect passphrase or damaged saved details."
                    ) from exc
                if op == "load":
                    return jsonify(notes=text)
            if op != "save":
                raise ValueError("No saved details for this writer.")
            notes = data.get("notes", "")
            if not notes.strip() or len(notes) > 16000:
                raise ValueError("Enter personal details before saving.")
            salt = os.urandom(16)
            payload = vault_key(data.get("password"), salt).encrypt(notes.encode())
            db.execute(
                "INSERT OR REPLACE INTO form_profiles VALUES (?,?,?)",
                (profile, salt, payload),
            )
            return jsonify(ok=True)
