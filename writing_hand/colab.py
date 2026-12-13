"""Create a portable GPU notebook with only the handwriting needed for this passage."""
import base64
import hashlib
import json
from pathlib import Path

from writing_hand.references import labeled_reference

ROOT = Path(__file__).resolve().parents[1]
FILES = ("scripts/diffbrush/render_line.py", "scripts/diffbrush/cpu.patch",
         "scripts/trocr.py", "scripts/setup_trocr.py", "scripts/setup_tinystyler.py",
         "writing_hand/verification.py")


def encoded(raw):
    return base64.b64encode(raw).decode("ascii")


def build_notebook(lines, samples, references, page_size):
    images, rows = {}, []
    originals = dict(references)
    for line in lines:
        row = {"text": line}
        if line.strip():
            genuine = line in originals
            raw = originals[line] if genuine else labeled_reference(line, samples, references)[1]
            key = hashlib.sha256(raw).hexdigest()
            images[key] = encoded(raw)
            row.update(image=key, genuine=genuine)
        rows.append(row)
    payload = {"rows": rows, "images": images, "page_size": page_size}
    cells = []

    def cell(kind, source):
        item = dict(cell_type=kind, metadata={}, source=source.splitlines(True))
        if kind == "code":
            item.update(execution_count=None, outputs=[])
        cells.append(item)

    cell("markdown", """# Writing Hand · GPU export
In Google Colab choose **Runtime → Change runtime type → GPU**, then **Runtime → Run all**.
This notebook contains your approved passage and selected handwriting crops. Uploading it shares those with your Colab runtime.
DiffBrush generates new lines. Matching confirmed lines retain your original ink. TrOCR compares candidates within a soft 30-minute rendering target.
The last cell downloads a ZIP with the PDF, individual page images and a list of lines to review.""")
    bootstrap = """import base64, json, sys, tempfile
from pathlib import Path
work = Path(tempfile.mkdtemp(prefix="writing-hand-"))
"""
    for name in FILES:
        data = encoded((ROOT / name).read_text(encoding="utf8").encode())
        bootstrap += f"(work / {name!r}).parent.mkdir(parents=True, exist_ok=True)\n"
        bootstrap += f"(work / {name!r}).write_bytes(base64.b64decode({data!r}))\n"
    cell("code", bootstrap + "job = json.loads(base64.b64decode(" + repr(encoded(json.dumps(payload).encode())) + "))")
    for script in ("setup", "generate", "download"):
        cell("code", (ROOT / "scripts/colab" / f"{script}.py").read_text(encoding="utf8"))
    return json.dumps(dict(nbformat=4, nbformat_minor=4, metadata={
        "kernelspec": {"name":"python3", "language":"python", "display_name":"Python 3"},
        "accelerator":"GPU"}, cells=cells)).encode()
