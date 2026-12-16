# ruff: noqa: S102 - execute only generated notebook cells built from local source
import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from app import create_app
from writing_hand import layout
from writing_hand.handwriting_store import connect, enroll
from writing_hand.passage import identify


def source():
    im = Image.new("RGB", (1240, 1754), "white")
    draw = ImageDraw.Draw(im)
    lines = []
    for i, left in enumerate([140, 80, 88, 79]):
        top = 110 + 72 * i
        box = [left, top, 1090, top + 48]
        draw.rectangle([left, top + 5, left + 82, top + 41], fill="#162854")
        draw.rectangle([left + 105, top + 7, 1030, top + 38], fill="#162854")
        lines.append(
            {
                "id": str(i),
                "confirmed": True,
                "box": box,
                "text": "Two words",
                "words": [
                    {"box": [left, top, left + 82, top + 48]},
                    {"box": [left + 105, top, 1030, top + 48]},
                ],
            }
        )
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue(), lines


class PageLayout(unittest.TestCase):
    def test_measure_and_paginate(self):
        raw, lines = source()
        with Image.open(io.BytesIO(raw)) as paper:
            geo = layout.measure(paper, lines, {"0": "start"})
            strip = io.BytesIO()
            paper.crop(lines[0]["box"]).save(strip, "PNG")
        style = layout.settings([geo], {"layout": "personal", "paper": "ruled"})
        self.assertEqual((style["left"], style["pitch"], style["indent"]), (80, 72, 60))
        rows = layout.plan("\n".join(["One", "Two", "Three", ""] * 20), style)
        pages, boxes = layout.compose(
            rows, [strip.getvalue() if r["text"] else None for r in rows], style
        )
        self.assertGreater(len(pages), 2)
        self.assertEqual(len(boxes), 60)
        self.assertEqual(boxes[0]["box"][0], 140)
        for i, row in enumerate(boxes):
            x, y, r, b = row["box"]
            self.assertTrue(0 <= x < r <= layout.W and 0 <= y < b <= layout.FOOT)
            self.assertEqual((row["baseline"] - style["top"] - style["height"]) % 72, 0)
            if i and boxes[i - 1]["page"] == row["page"]:
                self.assertGreater(y, boxes[i - 1]["box"][3])

    def test_excessively_wide_or_blank_lines_are_flagged(self):
        style = layout.settings([], {"layout": "personal"})
        for width, height, fill in [(100, 30, "white"), (2200, 12, "black")]:
            buf = io.BytesIO()
            Image.new("L", (width, height), fill).save(buf, "PNG")
            with self.assertRaises(ValueError):
                layout.compose(layout.plan("Check.", style), [buf.getvalue()], style)

    def test_flow_and_identity(self):
        style = layout.settings(
            [], {"layout": "personal", "flow": "yes", "advance": "37"}
        )
        text = "Our  meeting is at 9:30 in Room 204.\n\nSame\nSame"
        rows = layout.plan(text, style)
        self.assertEqual("".join(text[a:b] for a, b in (r["span"] for r in rows)), text)
        self.assertTrue(any("9:30" in r["text"] for r in rows))
        identify(rows)
        self.assertNotEqual(rows[-2]["id"], rows[-1]["id"])
        with self.assertRaises(ValueError):
            layout.plan("x" * 62, style)


class Recovery(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name) / "test.sqlite"
        self.client = create_app(self.db).test_client()
        self.headers = {
            "X-Studio-Token": re.search(
                'name="studio-token" content="([^"]+)', self.client.get("/").text
            )[1]
        }
        self.raw, self.lines = source()
        self.regions = [{"word": "Two", "box": [140, 110, 230, 158]}]
        self.profile = enroll(
            self.db,
            "Ada",
            "Two words",
            io.BytesIO(self.raw),
            self.regions,
            reviewed_lines=self.lines,
            retain=True,
        )
        self.url = "/profiles/" + self.profile

    def post(self, suffix, **data):
        return self.client.post(self.url + suffix, headers=self.headers, data=data)

    def test_legacy_import_and_failed_append_are_atomic(self):
        with connect(self.db) as db:
            db.execute("INSERT INTO profiles VALUES ('old','Legacy','First sample')")
            db.execute("INSERT INTO samples VALUES ('old','First',?)", (self.raw,))
        with self.assertRaises(ValueError):
            enroll(
                self.db,
                "Legacy",
                "Two words",
                io.BytesIO(self.raw),
                [{"word": "Two", "box": [0, 0, 5000, 200]}],
                append="old",
            )
        with connect(self.db) as db:
            self.assertEqual(
                db.execute(
                    "SELECT count(*) FROM sheets WHERE profile='old'"
                ).fetchone()[0],
                0,
            )
        enroll(
            self.db,
            "Legacy",
            "Two words",
            io.BytesIO(self.raw),
            self.regions,
            append="old",
        )
        pages = self.client.get("/profiles/old/pages").json["pages"]
        self.assertEqual(len(pages), 2)
        self.assertEqual(pages[0]["stats"], {})
        self.client.post(
            "/profiles/old/pages/" + pages[1]["id"] + "/delete", headers=self.headers
        )
        with connect(self.db) as db:
            self.assertEqual(
                db.execute("SELECT essay FROM profiles WHERE id='old'").fetchone()[0],
                "First sample",
            )
            self.assertEqual(
                db.execute("SELECT image FROM samples WHERE profile='old'").fetchone()[
                    0
                ],
                self.raw,
            )

    def test_multiple_pages_and_cascade(self):
        enroll(
            self.db,
            "Ada",
            "Two",
            io.BytesIO(self.raw),
            self.regions,
            append=self.profile,
        )
        a, b = self.client.get(self.url + "/pages").json["pages"]
        self.assertTrue(a["retained"])
        self.assertFalse(b["retained"])
        self.assertEqual(
            self.client.get(self.url + "/pages/" + a["id"]).status_code, 200
        )
        self.assertEqual(self.post("/pages/" + b["id"] + "/delete").status_code, 204)
        self.assertEqual(self.post("/pages/" + a["id"] + "/delete").status_code, 400)
        self.assertEqual(self.post("/delete").status_code, 204)
        with connect(self.db) as db:
            for table in (
                "sheets",
                "examples",
                "reference_lines",
                "documents",
                "saved_ink",
            ):
                self.assertEqual(
                    db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0
                )

    def test_resume_lock_and_retry(self):
        counter = Path(self.tmp.name) / "count"
        worker = Path(self.tmp.name) / "worker.py"
        worker.write_text(
            """import base64,json,hashlib,sys
from pathlib import Path
for item in json.loads(Path(sys.argv[-1]).read_text()):
    raw = Path(item['reference']).read_bytes()
    log = Path(sys.argv[1])
    with log.open('a') as f:
        f.write(item['text']+'\\\\n')
    record = dict(key=item['key'],digest=hashlib.sha256(raw).hexdigest(),seconds=1,
        candidates=[dict(reading=item['text'],image=base64.b64encode(raw).decode())])
    Path(item['checkpoint']).write_text(json.dumps(record))
    if log.read_text().count('\\\\n')==1:
        sys.exit(1)
""".replace("\\\\n", "\\n")
        )
        form = {
            "text": "First line\nAt 9:30",
            "engine": "diffbrush",
            "quality": "fast",
            "layout": "personal",
            "format": "preview",
        }
        with patch.dict(
            os.environ,
            {
                "WRITING_HAND_SESSION_COMMAND": json.dumps(
                    [sys.executable, str(worker), str(counter)]
                )
            },
        ):
            self.assertEqual(self.post("/render", **form).status_code, 400)
            self.client = create_app(self.db).test_client()
            self.headers = {
                "X-Studio-Token": re.search(
                    'name="studio-token" content="([^"]+)', self.client.get("/").text
                )[1]
            }
            result = self.post("/render", **form)
            self.assertEqual(result.status_code, 200, result.data[:160])
            first, second = result.json["lines"]
            self.assertTrue(second["critical"])
            form.update(paper="ruled", locks=json.dumps([first["id"]]))
            self.assertEqual(self.post("/render", **form).status_code, 200)
            self.assertEqual(
                counter.read_text().splitlines(), ["First line", "At 9:30"]
            )
            self.assertEqual(
                self.post("/render", retry=first["id"], **form).status_code, 400
            )
            self.assertEqual(
                self.post("/render", retry=second["id"], **form).status_code, 200
            )
            self.assertEqual(
                counter.read_text().splitlines(), ["First line", "At 9:30", "At 9:30"]
            )
            with connect(self.db) as db:
                db.execute(
                    "UPDATE saved_ink SET digest='broken' WHERE key=?", (second["key"],)
                )
            self.assertEqual(self.post("/render", **form).status_code, 200)
            self.assertEqual(len(counter.read_text().splitlines()), 4)
            self.assertEqual(self.post("/clear").status_code, 204)
            self.assertIsNone(self.client.get(self.url + "/pages").json["document"])


class NotebookRecovery(unittest.TestCase):
    def test_portable_cached_composition(self):
        import base64
        import hashlib
        import zipfile

        from writing_hand.colab import build_notebook

        raw, lines = source()
        with Image.open(io.BytesIO(raw)) as im:
            buf = io.BytesIO()
            im.crop(lines[0]["box"]).save(buf, "PNG")
        strip = buf.getvalue()
        style = layout.settings([], {"layout": "personal", "paper": "ruled"})
        book = json.loads(
            build_notebook(["New line"], {"word": strip}, [], 22, style=style)
        )
        code = ["".join(c["source"]) for c in book["cells"] if c["cell_type"] == "code"]
        with (
            tempfile.TemporaryDirectory() as folder,
            patch("tempfile.mkdtemp", return_value=folder),
        ):
            scope = {}
            exec(code[0], scope)
            scope["SAVE_TO_DRIVE"] = False
            exec(code[1].split("if any(row.get(")[0], scope)
            calls = []

            def worker(*args):
                calls.append(1)
                (item,) = json.loads(args[-1].read_text())
                data = {
                    "key": item["key"],
                    "digest": hashlib.sha256(strip).hexdigest(),
                    "candidates": [
                        {
                            "image": base64.b64encode(strip).decode(),
                            "reading": "New line",
                        }
                    ],
                }
                Path(item["checkpoint"]).write_text(json.dumps(data))

            scope["setup_models"] = lambda: None
            scope["run"] = worker
            exec(code[2], scope)
            scope["job"]["style"]["ruled"] = False
            exec(code[2], scope)
            self.assertEqual(len(calls), 1)
            with zipfile.ZipFile(scope["archive"]) as archive:
                self.assertIn("grid-001.png", archive.namelist())
                self.assertIn("page-001.png", archive.namelist())
                self.assertEqual(
                    json.loads(archive.read("review.json"))["lines_to_review"], []
                )
            next(Path(folder, "recovery").glob("*.json")).write_text("{}")
            exec(code[2], scope)
            self.assertEqual(len(calls), 2)
