"""Build a private, dataset-backed Colab notebook from the local CVL 1.1 test set."""
import ast
import base64
import io
import json
import random
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.cvl.notebook import notebook  # noqa: E402
from writing_hand.colab import FILES  # noqa: E402

OUT = ROOT / "outputs/cvl"
SEED = 20261213


def prompts(test, writer, alphabet):
    # These files declare UTF-16 but contain single-byte Western European text.
    for page in ("1", "2", "3", "4"):
        xml = test / "xml" / f"{writer}-{page}_attributes.xml"
        if not xml.exists():
            continue
        root = ET.fromstring(xml.read_text(encoding="cp1252"))
        for line in root.findall('.//{*}AttrRegion[@fontType="2"][@attrType="2"]'):
            key = line.get("id")
            words = line.findall('./{*}AttrRegion[@attrType="1"]')
            labels = [word.get("text", "").strip() for word in words]
            if not all(labels) or any(w.get("id") != f"{key}-{i}" for i, w in enumerate(words)):
                continue
            text = " ".join(labels)
            if (20 <= len(text) <= 61 and not set(text) - set(alphabet)
                    and (test / "lines" / writer / f"{key}.tif").exists()):
                yield key, text


def line_image(path):
    with Image.open(path) as im:
        gray = im.convert("L")
    width = round(gray.width * 64 / gray.height)
    if not 200 <= width <= 1800:
        return None
    gray = ImageOps.autocontrast(gray, cutoff=(0.2, 0))
    gray = gray.resize((width, 64), Image.Resampling.LANCZOS)
    density = sum(gray.histogram()[:150]) / (width * 64)
    if not 0.01 < density < 0.4:
        return None
    out = io.BytesIO()
    gray.save(out, "WEBP", quality=88, method=5)
    return base64.b64encode(out.getvalue()).decode()


def select(test, alphabet):
    rng = random.Random(SEED)
    writers = sorted(p for p in (test / "lines").iterdir() if p.is_dir())
    rng.shuffle(writers)
    cases, images = [], {}
    for folder in writers:
        writer = folder.name
        targets = list(prompts(test, writer, alphabet))
        rng.shuffle(targets)
        if not targets:
            continue
        refs = sorted(folder.glob(f"{writer}-[1234]-*.tif"))
        rng.shuffle(refs)
        for ref in refs:
            if ref.stem.split("-")[1] == targets[0][0].split("-")[1]:
                continue
            with Image.open(ref) as im:
                if not 7 <= im.width / im.height <= 16:
                    continue
            source = line_image(ref)
            if source:
                break
        else:
            continue
        used = set()
        for key, text in targets:
            if key.split("-")[1] == ref.stem.split("-")[1] or text in used:
                continue
            target = line_image(folder / f"{key}.tif")
            if not target:
                continue
            images[ref.stem] = source
            images[key] = target
            used.add(text)
            cases.append(dict(writer=writer, reference=ref.stem, case=key, text=text, round=len(used)))
            if len(used) == 2:
                break
    cases.sort(key=lambda c: c["round"])
    return cases, images


def pack():
    test, = (ROOT / "dataset").glob("cvl-database-1-1/*/testset")
    # Read the adapter constant without importing PyTorch on the build machine.
    tree = ast.parse((ROOT / "scripts/diffbrush/render_line.py").read_text("utf8"))
    alphabet = next(ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
                    and n.targets[0].id == "IAM_ALPHABET")
    cases, images = select(test, alphabet)
    if not cases:
        raise ValueError("No labeled CVL test lines found.")
    print(len(cases), "cases,", len({c["writer"] for c in cases}), "writers,",
          len(images), "images,", sum(map(len, images.values())), "base64 bytes")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "inputs.json").write_text(json.dumps(dict(cases=cases, images=images)), "utf8")


if __name__ == "__main__":
    if "--reuse-inputs" not in sys.argv:
        pack()
    path = OUT / "Writing_Hand_CVL_T4_v2.ipynb"
    path.write_text(notebook((OUT / "inputs.json").read_text("utf8"), FILES), "utf8", newline="\n")
    print(path, path.stat().st_size, "bytes")
