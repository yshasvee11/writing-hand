import hashlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from scripts.cvl.build import prompts
from scripts.cvl.notebook import notebook
from scripts.cvl.report import capacity, checkpoint, metrics, restore
from scripts.cvl.session import evaluate_queue, publish
from writing_hand.colab import FILES


class MemoryStore:
    def __init__(self):
        self.files = {}
        self.data = {}

    def write(self, name, data):
        self.data[name] = data
        digest = hashlib.md5(data).hexdigest()
        self.files[name] = {"md5Checksum": digest}
        return digest

    def read(self, name):
        return self.data[name]


class CVLEvaluation(unittest.TestCase):
    def setUp(self):
        self.case = dict(case="0001-1-1", writer="0001", reference="0001-2-0",
                         text="a b", round=1)
        buf = io.BytesIO()
        Image.new("L", (100, 64), 45).save(buf, format="PNG")
        self.png = buf.getvalue()
        self.row = dict(self.case, first_char_edits=2, first_word_edits=1,
                        final_char_edits=1, final_word_edits=1, real_char_edits=0,
                        real_word_edits=0, run_id="test", render_s=4, total_s=5, blank=0,
                        style_distance=None, image_sha256=hashlib.sha256(self.png).hexdigest())
        self.store = MemoryStore()

    def test_corpus_weighting(self):
        other = dict(self.row, text="another", final_char_edits=0, final_word_edits=0)
        result = metrics([self.row, other])
        self.assertEqual(result["final_cer_pct"], 10)
        self.assertEqual(result["final_wer_pct"], 33.333)
        self.assertEqual(result["final_exact_pct"], 50)
        self.assertEqual(result["writers"], 1)
        self.assertIsNone(result["mean_style_distance"])

    def test_interrupted_before_index_and_missing_or_corrupt_png(self):
        name = self.case["case"] + ".png"
        self.store.write(name, checkpoint(self.row, self.png))
        self.store.write("index.json", b"{")
        rows = restore(self.store, [self.case], "test")
        self.assertEqual(len(rows), 1)
        self.assertFalse(restore(self.store, [self.case], "different"))
        publish(self.store, rows, 2)
        self.assertIn(b"1 to 35", self.store.read("by_length.csv"))
        self.assertEqual(json.loads(self.store.read("summary.json"))["remaining"], 1)
        self.assertEqual(restore(self.store, [self.case], "test"), rows)
        self.store.write(name, b"partial")
        self.assertFalse(restore(self.store, [self.case], "test"))
        self.store.files.pop(name)
        self.assertFalse(restore(self.store, [self.case], "test"))

    def test_no_worker_when_finished_or_too_little_time(self):
        self.assertEqual(capacity(210, [10, 10]), 10)
        self.assertEqual(capacity(90, [2]), 0)
        with patch("subprocess.Popen") as proc:
            for rows, deadline in [({self.case["case"]: self.row}, float("inf")), ({}, 0)]:
                evaluate_queue(self.store, rows, [self.case], "test", Path("."), deadline,
                               "python", Path("."), "mock")
            proc.assert_not_called()

    def test_worker_saves_first_result_before_next_request(self):
        second = dict(self.case, case="0001-1-2")
        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            script = work / "scripts/cvl/worker.py"
            script.parent.mkdir(parents=True)
            script.write_text(
                "import json, sys\n"
                "print('READY', flush=True)\n"
                "for i, line in enumerate(sys.stdin):\n"
                "    if i: break\n"
                f"    print(json.dumps([{self.row!r}, 'test.png']), flush=True)\n",
                encoding="utf8",
            )
            (work / "test.png").write_bytes(self.png)
            rows = {}
            with self.assertRaisesRegex(RuntimeError, "Inference stopped"):
                evaluate_queue(self.store, rows, [self.case, second], "test", work,
                               10**12, sys.executable, work, "mock")
            self.assertEqual(list(self.store.files), ["0001-1-1.png"])
            self.assertEqual(restore(self.store, [self.case, second], "test"), rows)

    def test_notebook_embeds_data_and_compiles(self):
        inputs = json.dumps({"cases": [self.case], "images": {}})
        book = json.loads(notebook(inputs, FILES))
        self.assertEqual(book["metadata"]["colab"]["gpuType"], "T4")
        self.assertIn(self.case["case"], "".join(book["cells"][2]["source"]))
        for cell in book["cells"]:
            if cell["cell_type"] == "code":
                compile("".join(cell["source"]), "<notebook>", "exec")

    def test_handwriting_only_and_complete_labels(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "lines/0001").mkdir(parents=True)
            (root / "xml").mkdir()
            (root / "lines/0001/0001-1-1.tif").touch()
            xml = root / "xml/0001-1_attributes.xml"
            line = ('<AttrRegion fontType="2" attrType="2" id="0001-1-1">'
                    '<AttrRegion attrType="1" id="0001-1-1-0" text="abcdefghijklmnopqrst"/>'
                    '</AttrRegion>')
            xml.write_text('<?xml version="1.0" encoding="UTF-16"?><Page>' + line +
                           line.replace('fontType="2"', 'fontType="1"') +
                           line.replace('1-1-0', '1-1-2') + '</Page>', encoding="cp1252")
            self.assertEqual(list(prompts(root, "0001", "abcdefghijklmnopqrst")),
                             [("0001-1-1", "abcdefghijklmnopqrst")])
