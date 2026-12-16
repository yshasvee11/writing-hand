"""Local checkpoints. Page placement never enters the cache key."""

import base64
import json
import secrets
from io import BytesIO
from pathlib import Path

from PIL import Image

from .handwriting_store import connect
from .passage import digest, identify, read_checkpoint, references_for


class Document:
    def __init__(self, db_path, profile, form, rows, revision):
        self.path, self.profile, self.form = db_path, profile, form
        self.rows, self.revision = rows, revision
        identify(rows)
        self.images = [None] * len(rows)
        self.locks = json.loads(form.get("locks", "[]"))
        if (
            not isinstance(self.locks, list)
            or not all(isinstance(k, str) for k in self.locks)
            or not set(self.locks).issubset({r["id"] for r in rows})
        ):
            raise ValueError(
                "Unlock affected lines before changing their text or breaks."
            )
        if form.get("retry") in self.locks:
            raise ValueError("Unlock the line before replacing it.")
        self.info = {}
        self.pending = {}

    def save(self, placements=None):
        if not self.path:
            return
        fields = {
            k: v for k, v in self.form.items() if k not in ("retry", "choice", "format")
        }
        value = {"form": fields, "rows": self.rows, "placements": placements}
        with connect(self.path) as db:
            self.check(db)
            db.execute(
                "INSERT OR REPLACE INTO documents VALUES (?,?)",
                (self.profile, json.dumps(value)),
            )

    def check(self, db):
        current = [
            r[0]
            for r in db.execute(
                "SELECT id FROM sheets WHERE profile=? ORDER BY rowid", (self.profile,)
            )
        ]
        if (
            current != self.revision
            or not db.execute(
                "SELECT 1 FROM profiles WHERE id=?", (self.profile,)
            ).fetchone()
        ):
            raise ValueError("The profile changed. Refresh and preview it again.")

    def commit(self, index, raw, info):
        row = self.rows[index]
        with Image.open(BytesIO(raw)) as image:
            if image.width * image.height > 4_000_000:
                raise ValueError("Worker image exceeds the allowed size.")
            image.verify()
        self.images[index], self.info[index] = raw, info
        if self.path:
            with connect(self.path) as db:
                self.check(db)
                db.execute(
                    "INSERT OR REPLACE INTO saved_ink VALUES (?,?,?,?,?)",
                    (self.profile, row["key"], raw, json.dumps(info), digest(raw)),
                )

    def load(self, index):
        if not self.path:
            return False
        row = self.rows[index]
        with connect(self.path) as db:
            saved = db.execute(
                "SELECT * FROM saved_ink WHERE profile=? AND key=?",
                (self.profile, row["key"]),
            ).fetchone()
        if not saved or digest(saved["image"]) != saved["digest"]:
            return False
        self.images[index], self.info[index] = saved["image"], json.loads(saved["info"])
        return True

    def prepare(self, directory, samples, references, quality, model):
        items = []
        coherent = self.form.get("coherent") == "yes"
        refs = references_for(self.rows, samples, references, coherent)
        retry = self.form.get("retry")
        for index, (token, raw, genuine) in enumerate(refs):
            if not raw:
                continue
            row = self.rows[index]
            if not quality:
                token = max(
                    samples, key=lambda w: (len(set(w) & set(row["text"])), len(w))
                )
                raw = samples[token]
            row.update(reference=digest(raw), model=model, genuine=genuine)
            row["key"] = digest(
                json.dumps(
                    [row["id"], model, row["reference"], quality, genuine]
                ).encode()
            )
            if genuine:
                self.images[index] = raw
                self.info[index] = {"original": True}
                continue
            loaded = self.load(index)
            if loaded and retry != row["id"]:
                continue
            if row["id"] in self.locks:
                raise ValueError(
                    "A locked line is unavailable for this model or reference. Restore settings or unlock it."
                )
            if retry == row["id"] and self.form.get("choice") is not None:
                choice = int(self.form["choice"])
                options = self.info.get(index, {}).get("alternatives", [])
                if not 0 <= choice < len(options):
                    raise ValueError("Preview the line again to choose an alternative.")
                selected = options.pop(choice)
                prior = self.info[index].copy()
                prior.pop("alternatives")
                options.append(
                    dict(prior, image=base64.b64encode(self.images[index]).decode())
                )
                self.commit(
                    index,
                    base64.b64decode(selected.pop("image")),
                    dict(selected, alternatives=options),
                )
                continue
            ref = directory / f"reference-{index}.png"
            ref.write_bytes(raw)
            offset = (
                secrets.randbelow(2**30)
                if retry == row["id"]
                else int(row["id"][:7], 16)
            )
            item = {
                "text": row["text"],
                "reference": str(ref),
                "reference_text": token,
                "quality": quality,
                "output": str(directory / f"line-{index}.png"),
                "seed_offset": offset,
                "key": row["key"],
                "checkpoint": str(directory / f"done-{index}.json"),
            }
            self.pending[index] = item
            items.append(item)
        self.save()
        return items

    def checkpoints(self, legacy=False):
        for index, item in list(self.pending.items()):
            if legacy:
                raw = Path(item["output"]).read_bytes()
                info = {
                    "seed": item.get("seed", 42 + item["seed_offset"]),
                    "steps": item.get("steps", 50 if item["quality"] else 15),
                    "width": item.get("width", 1024),
                    "reading": item.get("reading"),
                }
            elif Path(item["checkpoint"]).exists():
                raw, info = read_checkpoint(item)
            else:
                continue
            self.commit(index, raw, info)
            del self.pending[index]
