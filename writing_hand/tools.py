"""Public workflow descriptions and private, local evaluation exports."""

import json
import os
from io import BytesIO
from pathlib import Path

from flask import jsonify, render_template, send_file

ROOT = Path(__file__).resolve().parents[1]

# Shared with the local agent adapter. Never include writer names or document data.
WORKFLOWS = (
    (
        "Enroll a writer",
        "/#profile",
        "Add multiple sheets, check OCR alignment, classify lines and calibrate letters. Choose whether to keep a local scan.",
    ),
    (
        "Compose a personal page",
        "/?tool=personal#compose",
        "Use measured margins, line spacing, indentation, ink and plain or ruled paper. Natural flow is optional.",
    ),
    (
        "Compare and correct",
        "/?tool=review#compose",
        "Compare the original grid and personal page using identical ink. Review readings, edit, regenerate, choose alternatives or lock lines.",
    ),
    (
        "Restore a draft",
        "/?tool=resume#compose",
        "Select a writer and restore the last draft. Verified cached lines can be reused. Clear the draft and ink when finished.",
    ),
    (
        "Fill a form",
        "/forms",
        "Find blank spaces, table rows, checkboxes and PDF fields. Match details and receipts, correct positions, review and export PDF or PNG.",
    ),
    (
        "Save reusable details",
        "/forms#details",
        "Load or save passphrase-encrypted text per writer after choosing a form. Review payments separately. Leave declarations and signatures for personal approval.",
    ),
    (
        "Export with Colab",
        "/?tool=colab#compose",
        "Download a private GPU notebook with approved text and selected crops. Drive recovery is enabled by default. Review the output ZIP.",
    ),
    (
        "Evaluate handwriting",
        "/tools#evaluation",
        "Build the private CVL T4 notebook and review local independent recognition, writer retrieval and held-out layout results.",
    ),
)


def capabilities():
    return {
        "workflows": [
            {"title": title, "url": path, "description": body}
            for title, path, body in WORKFLOWS
        ],
        "neural": bool(
            os.getenv("WRITING_HAND_DIFFBRUSH_COMMAND")
            or os.getenv("WRITING_HAND_SESSION_COMMAND")
        ),
        "ocr": bool(
            os.getenv("WRITING_HAND_OCR_COMMAND")
            or os.getenv("WRITING_HAND_SESSION_COMMAND")
        ),
        "persistent_worker": bool(os.getenv("WRITING_HAND_SESSION_COMMAND")),
        "rewrite_model": bool(os.getenv("WRITING_HAND_REWRITE_COMMAND")),
        "cvl_inputs": (ROOT / "outputs/cvl/inputs.json").is_file(),
    }


def evaluation_notebook():
    from scripts.cvl.notebook import notebook
    from writing_hand.colab import FILES

    source = ROOT / "outputs/cvl/inputs.json"
    if not source.is_file():
        raise ValueError("Prepare local CVL inputs with scripts/cvl/build.py first.")
    return notebook(source.read_text(encoding="utf8"), FILES).encode()


def reports():
    """Allowlist aggregate values. Individual readings and study keys stay on disk."""
    result = {}
    try:
        raw = json.loads(
            (ROOT / "outputs/cvl/independent.json").read_text(encoding="utf8")
        )["summary"]
        result["recognition"] = {
            "lines": int(raw["lines"]),
            "writers": int(raw["writers"]),
            "rows": [
                (
                    title,
                    *[
                        round(float(raw[key][m]["rate"]) * 100, 2)
                        for m in ("cer", "wer")
                    ],
                    round(float(raw[key]["retrieval"]["1"]) * 100, 2)
                    if key != "selector"
                    else None,
                )
                for key, title in (
                    ("generated", "Generated · independent OCR"),
                    ("real", "Original · independent OCR"),
                    ("selector", "Generated · selector OCR"),
                )
            ],
        }
    except (OSError, KeyError, ValueError, TypeError):
        pass
    try:
        raw = json.loads(
            (ROOT / "outputs/page-study-holdout/summary.json").read_text(
                encoding="utf8"
            )
        )
        result["layout"] = {
            "pairs": int(raw["pairs"]),
            "rows": [
                (
                    title,
                    round(float(raw["errors_px"][field]["grid"]), 2),
                    round(float(raw["errors_px"][field]["personal"]), 2),
                )
                for field, title in (
                    ("left", "Left margin"),
                    ("pitch", "Line spacing"),
                    ("height", "Line height"),
                    ("right_variation", "Right edge variation"),
                )
            ],
        }
    except (OSError, KeyError, ValueError, TypeError):
        pass
    return result


def register_tools(app, csrf):
    @app.get("/api/capabilities")
    def available_tools():
        return jsonify(capabilities())

    @app.get("/tools")
    def tool_index():
        return render_template(
            "tools.html", tools=capabilities(), reports=reports(), csrf=csrf
        )

    @app.post("/tools/evaluation")
    def cvl_notebook():
        return send_file(
            BytesIO(evaluation_notebook()),
            mimetype="application/x-ipynb+json",
            as_attachment=True,
            download_name="writing-hand-cvl-t4.ipynb",
        )
