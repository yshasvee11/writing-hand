"""Assemble the Colab cells. The dataset stays inside the private output notebook."""
import ast
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def notebook(inputs, files):
    setup = (ROOT / "scripts/colab/setup.py").read_text("utf8")
    sources = {name: (ROOT / name).read_text("utf8") for name in files}
    for name in ["report", "worker", "session", "drive_store"]:
        sources[f"scripts/cvl/{name}.py"] = (HERE / f"{name}.py").read_text("utf8")
    data = json.loads(inputs)
    cases = data["cases"]
    count = len({case["writer"] for case in cases})
    run_id = hashlib.sha256((inputs + json.dumps(sources, sort_keys=True) + setup).encode()).hexdigest()[:12]
    cells = []

    def cell(kind, source, hidden=False):
        content = source.strip() + "\n"
        item = dict(cell_type=kind, metadata={}, source=content.splitlines(keepends=True))
        if kind == "code":
            ast.parse(content)
            item.update(execution_count=None, outputs=[])
        if hidden:
            item["metadata"]["cellView"] = "form"
        cells.append(item)

    def md(source):
        cell("markdown", source)

    def code(source, hidden=False):
        cell("code", source, hidden)

    md(f"""# Writing Hand · CVL evaluation
**DiffBrush IAM · TrOCR small · {count} test writers · {len(cases)} available lines**

1. Select **Runtime → Change runtime type → T4 GPU**, then **Run all**. Allow Google Drive access when prompted. Keep this notebook private because it contains CVL samples.
2. Each session targets **60 minutes** from the first cell including authorization, setup and downloads. After a few cases the estimate uses actual inference and Drive times. A slow download, case or network retry can overrun the target.
3. After a disconnect, **Run all** in the same account. Confirmed images are skipped. Each session gets a fresh time budget. Use one session at a time. Set **REPORT_ONLY** to read partial results without a GPU.

The queue gives each eligible writer one turn before a second, in a fixed shuffled order. A partial run describes the processed subset. The last cell shows actual performance and examples.""")
    code(f'''#@title 1 · Session settings
import time
started = time.monotonic()
MINUTES = 60 #@param {{type:"integer"}}
REPORT_ONLY = False #@param {{type:"boolean"}}
deadline = started + MINUTES * 60
run_id = "{run_id}"
folder_name = "Writing Hand CVL - " + run_id
print("My Drive /", folder_name)
''', True)
    bootstrap = '''#@title 2 · Unpack the embedded test lines and project code
import base64, io, json, sys, tempfile
from pathlib import Path
work = Path(tempfile.mkdtemp(prefix="writing-hand-cvl-"))
'''
    for name, source in sources.items():
        bootstrap += f"(work / {name!r}).parent.mkdir(parents=True, exist_ok=True)\n"
        bootstrap += f"(work / {name!r}).write_text({source!r}, encoding='utf8')\n"
    bootstrap += "cases = [\n" + "".join(f"    {c!r},\n" for c in cases) + "]\n"
    bootstrap += "images = {\n" + "".join(f"    {k!r}: {v!r},\n" for k, v in data["images"].items()) + "}\n"
    bootstrap += '''for key, encoded in images.items():
    (work / (key + ".webp")).write_bytes(base64.b64decode(encoded, validate=True))
del images
sys.path.insert(0, str(work / "scripts/cvl"))
from drive_store import DriveStore
from report import restore
from session import evaluate_queue, publish
print(len(cases), "cases ready.")
'''
    code(bootstrap, True)
    md("""### Save and resume
Drive receives one PNG with the metrics embedded after each line. A matching server checksum confirms the upload. The progress index, CSVs and summary are refreshed every ten lines and on exit. If the index lags, the next run recovers scores from the PNGs. An unfinished or unconfirmed case may be repeated.""")
    code('''from google.colab import auth
import google.auth
from googleapiclient.discovery import build
auth.authenticate_user()
credentials, _ = google.auth.default()
store = DriveStore(build("drive", "v3", credentials=credentials, cache_discovery=False), folder_name)
folder_url = "https://drive.google.com/drive/folders/" + store.folder
print(folder_url)
rows = restore(store, cases, run_id)
print(f"Recovered {len(rows)}/{len(cases)} lines.")
if rows:
    publish(store, rows, len(cases))
''')
    md("""### Load the models
Downloads the pinned DiffBrush code, checkpoint, VAE and TrOCR weights. If the public DiffBrush download is rate-limited, put your existing **DiffBrush-ckpt.pt** at the top level of **My Drive** and run again. Its SHA-256 is checked before loading.""")
    code("#@title 3 · Prepare the GPU environment\n" + setup + '''
if not REPORT_ONLY and len(rows) < len(cases):
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("Select a T4 GPU, or enable REPORT_ONLY and run all.")
    store.optional_checkpoint(weights / "DiffBrush-ckpt.pt")
    setup_models()
''', True)
    code('''if not REPORT_ONLY and len(rows) < len(cases):
    try:
        evaluate_queue(store, rows, cases, run_id, work, deadline, runtime_python, upstream,
                       torch.cuda.get_device_name(0))
    finally:
        publish(store, rows, len(cases))
    print(f"Saved {len(rows)} lines. Session time {(time.monotonic() - started)/60:.1f} minutes.")
    print(folder_url)
''')
    md("""## How to read the results
- **CER and WER** are total character or word edits divided by total target characters or words. Lower is better. Insertions can push them above 100%. Text comparison preserves case and punctuation, including spaces for CER. **Exact** means the whole OCR line matches.
- **First** uses one 50-step sample. **Selected** follows the studio's OCR ranking with 50, 15 and 50 steps, then one more 50-step attempt for unresolved lines. When OCR detects excess letters or digits, a 15-step retry can use a narrower canvas based on the ratio of requested to recognized characters. Word errors and then style break character-error ties. The last attempt can use a narrower canvas. The same OCR selects and evaluates candidates, so selected scores can be optimistic. Compare first-pass errors and inspect the examples.
- **Real** measures TrOCR on held-out real handwriting against the same CVL word labels. OCR errors and omitted punctuation in labels can affect all readings. The real image is never used to rank candidates.
- **Style distance** compares stroke thickness, lean and ink density against the real target. Zero means matching descriptors. This is a heuristic, not a writer identity score. Blank or missing ink is excluded from style pairs. Timing excludes setup and Drive. Render includes candidate OCR. Evaluation adds the real-line comparison.
- **summary.json**, **by_length.csv**, **per_writer.csv** and **per_line.csv** are cumulative. Use the line IDs to find generated PNGs. Review the largest errors first.""")
    code((HERE / "results.py").read_text("utf8"))
    md(f"""### Dataset and reproducibility
CVL 1.1 test split, English pages 1–4, seed 20261213. Each target has complete word labels, 20–61 supported characters, and a same-writer style crop from another page. Images are contrast adjusted and resized to 64 pixels high, then WebP compressed. No training or personal studio profiles are included. Run fingerprint **{run_id}**.

CVL is for non-commercial research under CC BY-NC 3.0. Credit Florian Kleber, Stefan Fiel, Markus Diem and Robert Sablatnig, *CVL-Database: An Off-line Database for Writer Retrieval, Writer Identification and Word Spotting*, ICDAR 2013, pp. 560–564. See the downloaded dataset readme for terms.""")
    return json.dumps(dict(nbformat=4, nbformat_minor=4, metadata={
        "kernelspec": {"name": "python3", "language": "python", "display_name": "Python 3"},
        "accelerator": "GPU", "colab": {"gpuType": "T4"}}, cells=cells),
        ensure_ascii=False, indent=1)
