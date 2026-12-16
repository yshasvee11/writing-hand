"""Persist short-lived alignment drafts with atomic revision checks."""

import base64
import json
import os
import subprocess
from io import BytesIO
from uuid import uuid4

from flask import abort, jsonify, request
from PIL import Image, ImageOps

from writing_hand.handwriting_store import connect, enroll, sheet_options


def register_enrollment(app, db_path, worker_slot, command_args, on_change=None):
    with connect(db_path) as db:
        db.execute("""CREATE TABLE IF NOT EXISTS enrollment_drafts(
                   id TEXT PRIMARY KEY, revision INTEGER NOT NULL, reviewed TEXT NOT NULL,
                   page BLOB NOT NULL, touched INTEGER NOT NULL)""")
        db.execute("DELETE FROM enrollment_drafts WHERE touched < unixepoch()-86400")

    def find(draft):
        with connect(db_path) as db:
            row = db.execute(
                "SELECT * FROM enrollment_drafts WHERE id=? AND touched>=unixepoch()-86400",
                (draft,),
            ).fetchone()
        if row is None:
            abort(404, description="The enrollment draft has expired.")
        return row

    def guides(result, raw):
        from writing_hand.layout import baseline

        with Image.open(BytesIO(raw)) as src:
            paper = ImageOps.exif_transpose(src).convert("L")
        for line in result["lines"]:
            left, top, right, bottom = line["box"]
            crop = paper.crop((left, top, right, bottom))
            crop.thumbnail((1200, 160))
            line["baseline"] = top + baseline(crop) * (bottom - top) / crop.height
        return result

    @app.post("/enrollment/analyze")
    def analyze():
        from writing_hand_enrollment import analyze_page

        upload = request.files.get("image")
        transcript = request.form.get("essay", "").strip()
        if upload is None or not transcript or len(transcript) > 50000:
            raise ValueError("Upload a handwritten page and its transcript.")
        page = upload.read()
        try:
            with Image.open(BytesIO(page)) as src:
                if (
                    src.format not in {"JPEG", "PNG"}
                    or src.width * src.height > 20_000_000
                ):
                    raise ValueError("Choose a JPEG or PNG page under 20 megapixels.")
        except (OSError, Image.DecompressionBombError) as exc:
            raise ValueError("The page image could not be read.") from exc
        if request.form.get("ocr") == "yes":
            command = os.getenv("WRITING_HAND_OCR_COMMAND")
            if not command:
                raise ValueError(
                    "OCR is unavailable. Retry with the OCR option cleared."
                )
            with worker_slot():
                try:
                    payload = {
                        "image": base64.b64encode(page).decode("ascii"),
                        "transcript": transcript,
                    }
                    worker = subprocess.run(
                        [*command_args(command), "analyze"],
                        input=json.dumps(payload),
                        capture_output=True,
                        text=True,
                        encoding="utf-8",
                        check=True,
                        timeout=600,
                    )
                    result = json.loads(worker.stdout)
                    if (
                        not isinstance(result, dict)
                        or not isinstance(result.get("lines"), list)
                        or result.get("revision") != 1
                        or result.get("transcript") != transcript
                    ):
                        raise ValueError("Invalid OCR result.")
                except (
                    OSError,
                    ValueError,
                    subprocess.SubprocessError,
                    Image.DecompressionBombError,
                ) as exc:
                    raise ValueError(
                        "OCR failed. Clear the OCR option and retry using image geometry."
                    ) from exc
        else:
            result = analyze_page(page, transcript)
        draft = uuid4().hex
        with connect(db_path) as db:
            db.execute(
                "DELETE FROM enrollment_drafts WHERE touched < unixepoch()-86400"
            )
            db.execute(
                "INSERT INTO enrollment_drafts VALUES (?,?,?,?,unixepoch())",
                (draft, result["revision"], json.dumps(result), page),
            )
        return jsonify(draft=draft, analysis=guides(result, page)), 201

    @app.post("/enrollment/<draft>/review")
    def review(draft):
        from writing_hand_enrollment.review import apply_corrections

        row = find(draft)
        body = request.get_json()
        if (
            not isinstance(body, dict)
            or not isinstance(body.get("operations"), list)
            or not 1 <= len(body["operations"]) <= 300
        ):
            raise ValueError("Provide a list of review edits.")
        if body.get("revision") != row["revision"]:
            return jsonify(
                error="The draft changed. Restart detection or reload this draft."
            ), 409
        result = apply_corrections(
            json.loads(row["reviewed"]), row["revision"], body["operations"]
        )
        with connect(db_path) as db:
            updated = db.execute(
                "UPDATE enrollment_drafts SET reviewed=?,revision=?,touched=unixepoch() WHERE id=? AND revision=?",
                (json.dumps(result), result["revision"], draft, row["revision"]),
            ).rowcount
        if not updated:
            return jsonify(error="The draft changed while edits were being saved."), 409
        return jsonify(analysis=guides(result, row["page"]))

    @app.post("/enrollment/<draft>/save")
    def complete(draft):
        from writing_hand.glyph_renderer import extract_atlas
        from writing_hand_enrollment.review import export_confirmed_words

        row = find(draft)
        if request.form.get("revision", type=int) != row["revision"]:
            return jsonify(error="Review revision is stale."), 409
        name = request.form.get("name", "").strip()
        if not 1 <= len(name) <= 100 or request.form.get("consent") != "yes":
            raise ValueError("Provide a writer name and confirm permission.")
        analysis = json.loads(row["reviewed"])
        with Image.open(BytesIO(row["page"])) as src:
            page = ImageOps.exif_transpose(src).convert("RGB")
        regions = export_confirmed_words(page, analysis, row["revision"])
        if not regions:
            raise ValueError("Confirm at least one word crop before saving.")
        file = request.files.get("calibration")
        atlas = extract_atlas(file.read()) if file and file.filename else None
        profile = enroll(
            db_path,
            name,
            analysis["transcript"],
            BytesIO(row["page"]),
            regions,
            atlas,
            draft=(draft, row["revision"]),
            reviewed_lines=analysis["lines"],
            **sheet_options(request.form),
        )
        if on_change and request.form.get("append"):
            on_change(profile)
        return jsonify(profile=profile), 201

    @app.post("/enrollment/<draft>/discard")
    def discard(draft):
        with connect(db_path) as db:
            db.execute("DELETE FROM enrollment_drafts WHERE id=?", (draft,))
        return "", 204
