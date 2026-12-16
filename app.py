import hmac
import json
import os
import secrets
import subprocess
import tempfile
import textwrap
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from threading import BoundedSemaphore

from flask import Flask, abort, jsonify, render_template, request, send_file

from writing_hand import layout
from writing_hand.documents import Document
from writing_hand.handwriting_store import (
    connect,
    enroll,
    initialize,
    make_pages,
    sheet_options,
)
from writing_hand.local_style import review_warnings
from writing_hand.page_routes import measurements, preview, register_pages
from writing_hand.passage import digest

WORKER_SLOT = BoundedSemaphore(1)
IAM_ALPHABET = set(
    " _!\"#&'()*+,-./0123456789:;?ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
)


@contextmanager
def worker_slot():
    if not WORKER_SLOT.acquire(blocking=False):
        abort(429, description="A model is running. Try again when it finishes.")
    try:
        yield
    finally:
        WORKER_SLOT.release()


def command_args(value):
    argv = json.loads(value)
    if (
        not isinstance(argv, list)
        or not argv
        or any(not isinstance(arg, str) or not arg for arg in argv)
    ):
        raise ValueError("Invalid worker command.")
    return argv


LINES_PER_PAGE = 22


def passage_lines(content):
    content = content.replace("\r\n", "\n").replace("\r", "\n").expandtabs(4)
    if (
        not content.strip()
        or len(content) > 4000
        or set(content) - IAM_ALPHABET - {"\n"}
    ):
        raise ValueError(
            "Use up to 4,000 English letters, digits, spaces and supported IAM punctuation."
        )
    lines = []
    for paragraph in content.split("\n"):
        lines.extend(textwrap.wrap(paragraph, width=61, break_on_hyphens=False) or [""])
    if len(lines) > 96:
        raise ValueError(
            "This passage exceeds 96 handwriting lines. Split it into smaller documents."
        )
    return lines


def neural_pages(
    command,
    content,
    samples,
    fmt,
    stop=None,
    *,
    quality=False,
    reference_lines=(),
    doc=None,
    style=None,
):
    from writing_hand.verification import render_quality, render_verified, run_worker

    passage_lines(content)
    style = style or layout.settings([], {})
    doc = doc or Document(None, None, {}, layout.plan(content, style), [])
    if fmt == "png" and not style["personal"] and len(doc.rows) > LINES_PER_PAGE:
        raise ValueError("This passage spans multiple pages. Choose PDF.")
    with worker_slot(), tempfile.TemporaryDirectory() as td:
        directory = Path(td)
        session = os.getenv("WRITING_HAND_SESSION_COMMAND")
        ocr = os.getenv("WRITING_HAND_OCR_COMMAND")
        alternate = os.getenv("WRITING_HAND_ERUKU_COMMAND") if quality else None
        revision = os.getenv(
            "WRITING_HAND_MODEL_REVISION", "diffbrush-da9addc-ed0d6059-v3"
        )
        model = digest(
            json.dumps([revision, session, command, ocr, alternate]).encode()
        )
        items = doc.prepare(directory, samples, reference_lines, quality, model)
        manifest = directory / "lines.json"
        manifest.write_text(json.dumps(items), encoding="utf-8")
        try:
            if items and session:
                try:
                    run_worker(
                        [*command_args(session), "--manifest", str(manifest)],
                        stop=stop,
                        poll=doc.checkpoints,
                        check=True,
                        capture_output=True,
                        timeout=240 + 1800 * len(items),
                    )
                finally:
                    doc.checkpoints()
                if doc.pending:
                    raise ValueError(
                        "Some lines were interrupted. Preview again to resume."
                    )
            elif items:
                renderer = render_quality if quality else render_verified
                options = (
                    {"alternate_command": command_args(alternate)} if alternate else {}
                )
                renderer(
                    command_args(command),
                    manifest,
                    items,
                    command_args(ocr) if ocr else None,
                    stop,
                    **options,
                )
                doc.checkpoints(legacy=True)
            pages, boxes = layout.compose(doc.rows, doc.images, style)
            doc.save(boxes)
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError(
                "DiffBrush could not generate the passage. Check the configured worker and weights."
            ) from exc
    flagged = [
        i + 1
        for i, info in doc.info.items()
        if info.get("reading") is not None and info["reading"] != doc.rows[i]["text"]
    ]
    return pages, flagged if ocr or session else None


def create_app(database=None):
    app = Flask(__name__)
    app.config.update(
        MAX_CONTENT_LENGTH=12 * 1024 * 1024,
        TRUSTED_HOSTS=["localhost", "127.0.0.1", "[::1]"],
    )
    db_path = database or Path(__file__).parent / "data" / "studio.sqlite3"
    initialize(db_path)
    from writing_hand.enrollment_routes import register_enrollment

    register_enrollment(
        app, db_path, worker_slot, command_args, lambda profile: exports.forget(profile)
    )
    csrf = secrets.token_hex(32)

    from writing_hand.forms import register_forms
    from writing_hand.tools import register_tools

    register_forms(app, db_path, csrf, neural_pages)
    register_tools(app, csrf)

    @app.before_request
    def check_request():
        if request.path.startswith("/forms/"):
            request.max_content_length=36*1024*1024
        if request.method == "POST" and not hmac.compare_digest(
            request.headers.get("X-Studio-Token", ""), csrf
        ):
            abort(403)

    @app.errorhandler(ValueError)
    def invalid(exc):
        return jsonify(error=str(exc)), 400

    @app.errorhandler(429)
    def busy(exc):
        return jsonify(error=exc.description), 429

    @app.get("/")
    def index():
        with connect(db_path) as db:
            profiles = db.execute(
                "SELECT id,name FROM profiles ORDER BY name"
            ).fetchall()
        return render_template(
            "studio.html",
            ocr=bool(os.getenv("WRITING_HAND_OCR_COMMAND")),
            profiles=profiles,
            sample_available=Path(
                app.static_folder, "handwriting-sample.png"
            ).is_file(),
            csrf=csrf,
            rewrite=bool(os.getenv("WRITING_HAND_REWRITE_COMMAND")),
            diffbrush=bool(
                os.getenv("WRITING_HAND_DIFFBRUSH_COMMAND")
                or os.getenv("WRITING_HAND_SESSION_COMMAND")
            ),
        )

    @app.get("/calibration.png")
    def template():
        from writing_hand.glyph_renderer import template_png

        return send_file(
            BytesIO(template_png()),
            mimetype="image/png",
            as_attachment=True,
            download_name="calibration.png",
        )

    @app.post("/profiles")
    def save():
        form = request.form
        name = form.get("name", "").strip()
        essay = form.get("essay", "").strip()
        if (
            not 1 <= len(name) <= 100
            or not 1 <= len(essay) <= 50000
            or form.get("consent") != "yes"
        ):
            raise ValueError(
                "Provide a name, a transcript and permission to use these samples."
            )
        if "image" not in request.files:
            raise ValueError("Choose a page image.")
        atlas = None
        calibration = request.files.get("calibration")
        if calibration and calibration.filename:
            from writing_hand.glyph_renderer import extract_atlas

            atlas = extract_atlas(calibration.read())
        profile = enroll(
            db_path,
            name,
            essay,
            request.files["image"].stream,
            json.loads(form.get("regions", "[]")),
            atlas,
            **sheet_options(form),
        )
        if form.get("append"):
            exports.forget(profile)
        return jsonify(profile=profile), 201

    @app.post("/profiles/<profile>/delete")
    def delete(profile):
        with connect(db_path) as db:
            if not db.execute("DELETE FROM profiles WHERE id=?", (profile,)).rowcount:
                abort(404)
        exports.forget(profile)
        return "", 204

    def review_response(source, proposed):
        warnings = review_warnings(source, proposed)
        return jsonify(text=proposed, **({"warnings": warnings} if warnings else {}))

    @app.post("/profiles/<profile>/rewrite")
    def rewrite(profile):
        command = os.getenv("WRITING_HAND_REWRITE_COMMAND")
        with connect(db_path) as db:
            row = db.execute(
                "SELECT essay FROM profiles WHERE id=?", (profile,)
            ).fetchone()
        if row is None:
            abort(404)
        source = request.form.get("text", "").strip()
        if not source or len(source) > 4000:
            raise ValueError("Enter 1 to 4,000 characters.")
        if not command:
            from writing_hand.local_style import rewrite as local_rewrite

            return review_response(source, local_rewrite(source, [row["essay"]]))
        try:
            argv = command_args(command)
            with worker_slot():
                result = subprocess.run(
                    argv,
                    input=json.dumps({"text": source, "examples": [row["essay"]]}),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=300,
                    check=True,
                )
            proposed = json.loads(result.stdout)["text"]
            if (
                not isinstance(proposed, str)
                or not proposed.strip()
                or len(proposed) > 4000
            ):
                raise ValueError
        except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError):
            return jsonify(
                error="The rewrite worker did not return a usable passage. Your source text is available to edit."
            ), 502
        return review_response(source, proposed)

    def render_content(profile, form, stop=None):
        with connect(db_path) as db:
            geometry = measurements(db, profile)
            atlas = db.execute(
                "SELECT image FROM atlases WHERE profile=?", (profile,)
            ).fetchone()
            rows = db.execute(
                "SELECT token,image FROM samples WHERE profile=?", (profile,)
            ).fetchall()
            quality = (
                form.get("engine") == "diffbrush"
                and form.get("quality", "best") == "best"
            )
            references = (
                db.execute(
                    "SELECT transcript,image FROM reference_lines WHERE profile=?",
                    (profile,),
                ).fetchall()
                if quality
                else []
            )
        if not rows:
            abort(404)
        discrepancies = None
        engine = form.get("engine", "samples")
        samples = {r["token"]: r["image"] for r in rows}
        style = layout.settings(geometry, form)
        content = form.get("text", "")
        fmt = form.get("format", "pdf")
        doc = None
        if fmt == "preview" or engine == "diffbrush" or form.get("layout"):
            if not content.strip() or len(content) > 4000:
                raise ValueError("Enter 1 to 4,000 characters.")
            doc = Document(
                db_path,
                profile,
                form,
                layout.plan(content, style),
                [m["id"] for m in geometry],
            )
        if engine in {"glyphs", "essay_letters"}:
            if engine == "glyphs" and atlas is None:
                raise ValueError(
                    "Enroll a completed calibration sheet to use personal letters."
                )
            from writing_hand.glyph_renderer import render_page

            content = form.get("text", "")
            if not content.strip() or len(content) > 4000:
                raise ValueError("Enter 1 to 4,000 characters.")
            if engine == "essay_letters":
                from writing_hand.glyph_renderer import derive_atlas

                atlas_bytes = derive_atlas(samples)
            else:
                atlas_bytes = atlas["image"]
            if not doc:
                pages = render_page(atlas_bytes, content)
            missing = []
        elif engine == "diffbrush":
            command = os.getenv("WRITING_HAND_DIFFBRUSH_COMMAND") or os.getenv(
                "WRITING_HAND_SESSION_COMMAND"
            )
            if not command:
                raise ValueError("Configure the DiffBrush worker first.")
            pages, discrepancies = neural_pages(
                command,
                form.get("text", ""),
                samples,
                form.get("format", "pdf"),
                stop,
                quality=quality,
                reference_lines=references,
                doc=doc,
                style=style,
            )
            missing = []
        elif engine == "samples":
            if not doc:
                pages, missing = make_pages(content, samples)
        else:
            raise ValueError("Choose an available handwriting method.")
        if doc and engine != "diffbrush":
            missing = set()
            for i, row in enumerate(doc.rows):
                if not row["text"].strip():
                    continue
                if engine == "samples":
                    line, printed = make_pages(row["text"], samples, strip=True)
                    missing.update(printed)
                else:
                    line = render_page(atlas_bytes, row["text"], strip=True)
                buf = BytesIO()
                line[0].save(buf, "PNG")
                doc.images[i] = buf.getvalue()
            pages, boxes = layout.compose(doc.rows, doc.images, style)
            doc.save(boxes)
        if fmt == "preview":
            return preview(doc, style, missing)
        if fmt == "png" and len(pages) > 1:
            raise ValueError("This passage spans multiple pages. Choose PDF.")
        output = BytesIO()
        if fmt == "png":
            pages[0].save(output, format="PNG")
        elif fmt == "pdf":
            pages[0].save(
                output,
                format="PDF",
                resolution=150,
                save_all=True,
                append_images=pages[1:],
            )
        else:
            raise ValueError("Choose PNG or PDF.")
        return output.getvalue(), fmt, discrepancies, len(missing)

    def download(result):
        content, fmt, discrepancies, missing_count = result
        if fmt == "preview":
            return app.response_class(content, mimetype="application/json")
        response = send_file(
            BytesIO(content),
            mimetype="image/png" if fmt == "png" else "application/pdf",
            as_attachment=True,
            download_name=f"writing-hand.{fmt}",
        )
        if discrepancies is not None:
            response.headers["X-Review-Lines"] = ",".join(map(str, discrepancies))
        response.headers["X-Printed-Word-Types"] = str(missing_count)
        return response

    from writing_hand.export_jobs import Exports

    exports = Exports(render_content)
    register_pages(app, db_path, exports)

    @app.post("/profiles/<profile>/notebook")
    def notebook(profile):
        from writing_hand.colab import build_notebook

        passage_lines(request.form.get("text", ""))
        with connect(db_path) as db:
            samples = dict(
                db.execute(
                    "SELECT token,image FROM samples WHERE profile=?", (profile,)
                )
            )
            if not samples:
                abort(404)
            refs = list(
                db.execute(
                    "SELECT transcript,image FROM reference_lines WHERE profile=?",
                    (profile,),
                )
            )
            style = layout.settings(measurements(db, profile), request.form)
        plan = layout.plan(request.form["text"], style)
        data = build_notebook(
            [r["text"] for r in plan],
            samples,
            refs,
            LINES_PER_PAGE,
            style=style,
            plan=plan,
            coherent=request.form.get("coherent") == "yes",
        )
        return send_file(
            BytesIO(data),
            mimetype="application/x-ipynb+json",
            as_attachment=True,
            download_name="writing-hand.ipynb",
            max_age=0,
        )

    @app.post("/profiles/<profile>/render")
    def render(profile):
        return download(render_content(profile, request.form))

    @app.post("/profiles/<profile>/exports")
    def new_export(profile):
        if request.form.get("engine") != "diffbrush":
            raise ValueError("Background export supports DiffBrush.")
        with connect(db_path) as db:
            if (
                db.execute("SELECT 1 FROM profiles WHERE id=?", (profile,)).fetchone()
                is None
            ):
                abort(404)
        return launch_export(profile, request.form)

    def launch_export(profile, form):
        try:
            key = exports.start(profile, form)
        except RuntimeError as exc:
            return jsonify(error=str(exc)), 429
        return jsonify(job=key), 202

    def inspect_export(profile, key):
        try:
            return exports.inspect(profile, key)
        except KeyError:
            abort(404)

    @app.get("/profiles/<profile>/exports/<key>")
    def export_status(profile, key):
        state, error, _, _ = inspect_export(profile, key)
        return jsonify(state=state, error=error)

    @app.post("/profiles/<profile>/exports/<key>/cancel")
    def cancel_export(profile, key):
        try:
            state = exports.cancel(profile, key)
        except KeyError:
            abort(404)
        return jsonify(state=state)

    @app.post("/profiles/<profile>/exports/<key>/retry")
    def retry_export(profile, key):
        state, _, _, form = inspect_export(profile, key)
        if state not in {"failed", "cancelled"}:
            return jsonify(
                error="Wait for cancellation or failure before retrying."
            ), 409
        return launch_export(profile, form)

    @app.get("/profiles/<profile>/exports/<key>/file")
    def export_file(profile, key):
        state, _, result, _ = inspect_export(profile, key)
        if state != "ready":
            return jsonify(error="The export is not ready."), 409
        return download(result)

    @app.after_request
    def private_response(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    return app


if __name__ == "__main__":
    from waitress import serve

    port = int(os.getenv("WRITING_HAND_PORT", "8765"))
    print(f"Writing Hand is available at http://127.0.0.1:{port}", flush=True)
    serve(create_app(), host="127.0.0.1", port=port, channel_timeout=18000)
