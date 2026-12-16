"""Frozen, offline scoring of real and synthetic lines. Never imported by selection."""

import argparse
import base64
import hashlib
import json
import re
import sys
from io import BytesIO
from itertools import groupby
from pathlib import Path

import numpy as np
import timm
import torch
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "outputs/htr-vt"), str(ROOT)]
from model import HTR_VT

from writing_hand.verification import edit_distance

ALPHABET = (
    " !"
    + '"#&'
    + "'()*+,-./0123456789:;?ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"
)


def weights(name, digest):
    path = ROOT / f"weights/evaluation/{name}.pth"
    with path.open("rb") as source:
        if hashlib.file_digest(source, "sha256").hexdigest() != digest:
            raise ValueError("Unexpected evaluation checkpoint")
    return torch.load(path, map_location="cpu", weights_only=True, mmap=True)


def models():
    htr = HTR_VT.create_model(nb_cls=80, img_size=[64, 512])
    state = weights(
        "htr", "eee631c8fd6411c821eb014d0517cf3949bde3f8df6a7b79c30eb878b6a7b193"
    )
    htr.load_state_dict(state["state_dict_ema"])
    style = timm.create_model("mobilenetv2_100", pretrained=False, num_classes=0)
    state = weights(
        "style", "01d20e39c71957bd325979f62bfc198d2425f22911eba534ae21d47b3fc04494"
    )
    style.load_state_dict(
        {k[6:]: v for k, v in state.items() if k.startswith("model.")}
    )
    return htr.eval(), style.eval()


def encode(raw, htr, style):
    with Image.open(BytesIO(raw)) as im:
        gray = im.convert("L")
    w = max(1, int(gray.width * 64 / gray.height))
    canvas = Image.new("L", (512, 64), 255)
    canvas.paste(gray.resize((min(w, 512), 64)))
    ids = (
        htr(torch.tensor(np.array(canvas))[None, None].float() / 255)
        .argmax(-1)[0]
        .tolist()
    )
    reading = "".join(ALPHABET[k - 1] for k, _ in groupby(ids) if k)
    if style is None:
        return reading, None
    # Average word-sized windows as an exploratory retrieval proxy.
    line = Image.new("L", (max(256, w), 64), 255)
    line.paste(gray.resize((w, 64)))
    windows = [
        np.array(line.crop((x, 0, x + 256, 64)))
        for x in sorted({*range(0, line.width - 256, 192), line.width - 256})
    ]
    features = style(
        torch.tensor(np.stack(windows))[:, None].expand(-1, 3, -1, -1).float() / 127.5
        - 1
    )
    return reading, torch.nn.functional.normalize(features.mean(0), dim=0)


def metrics(rows, field):
    out = {}
    for name, tokens in [
        ("cer", list),
        ("wer", str.split),
        ("digits", lambda s: re.findall(r"\d", s)),
        ("punctuation", lambda s: re.findall(r"[^\w\s]", s)),
    ]:
        pairs = [(tokens(r["text"]), tokens(r[field])) for r in rows]
        total = sum(len(a) for a, b in pairs)
        edits = sum(edit_distance(a, b) for a, b in pairs)
        out[name] = {
            "edits": edits,
            "total": total,
            "rate": edits / total if total else None,
        }
    return out


@torch.inference_mode()
def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--index", type=Path)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "outputs/cvl/independent.json"
    )
    args = parser.parse_args()
    torch.set_num_threads(4)
    htr, style = models()
    index = args.index or next((ROOT / "outputs/collab-output").rglob("index.json"))
    images = json.loads((ROOT / "outputs/cvl/inputs.json").read_text())["images"]
    gallery, rows, vectors = {}, [], []
    for case in list(json.loads(index.read_text()).values())[: args.limit]:
        raw = (index.parent / (case["case"] + ".png")).read_bytes()
        if hashlib.md5(raw, usedforsecurity=False).hexdigest() != case["png_md5"]:
            raise ValueError(case["case"] + " checksum mismatch")

        def original(key, case=case):
            return encode(base64.b64decode(images[case[key]]), htr, style)

        writer = case["writer"]
        if writer not in gallery:
            gallery[writer] = original("reference")[1]
        real, a = original("case")
        generated, b = encode(raw, htr, style)
        vectors.append(torch.stack([a, b]))
        rows.append(
            {
                "writer": writer,
                "case": case["case"],
                "text": case["text"],
                "real": real,
                "generated": generated,
                "selector": case["final_ocr"],
            }
        )
        if len(rows) <= 3 or len(rows) % 50 == 0:
            print(len(rows), rows[-1], flush=True)
    sim = torch.stack(vectors) @ torch.stack(list(gallery.values())).T
    summary = {k: metrics(rows, k) for k in ("real", "generated", "selector")}
    summary.update(writers=len(gallery), lines=len(rows))
    for j, key in enumerate(("real", "generated")):
        ranks = []
        for row, order in zip(rows, sim[:, j].argsort(descending=True)):
            rank = order.tolist().index(list(gallery).index(row["writer"])) + 1
            row[key + "_rank"] = rank
            ranks.append(rank)
        summary[key]["retrieval"] = {
            k: sum(r <= k for r in ranks) / len(rows) for k in (1, 5)
        }
    print(summary)
    args.output.write_text(
        json.dumps({"summary": summary, "rows": rows}, indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    main()
