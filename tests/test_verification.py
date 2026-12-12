"""Cover selection, ties and reporting for OCR-assisted DiffBrush export."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from writing_hand.verification import render_verified


class VerifiedLines(unittest.TestCase):
    def test_retry_only_mismatches_and_report_actual_page_rows(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            manifest = root / "lines.json"
            items = [{"text": text, "output": str(root / f"line-{idx}.png")}
                     for idx, text in [(0, "good"), (2, "fix"), (5, "hold")]]
            manifest.write_text(json.dumps(items))
            calls = []

            def generator(args, **kwargs):
                path = Path(args[args.index("--manifest") + 1])
                contents = json.loads(path.read_text())
                calls.append(len(contents))
                for item in contents:
                    Path(item["output"]).write_bytes(path.name.encode())

            with patch("writing_hand.verification.subprocess.run", side_effect=generator), patch(
                "writing_hand.verification._recognize", side_effect=[["good", "f", "bold"], ["fix", "cold"]]
            ):
                rows = render_verified(["worker"], manifest, items, ["ocr"])
            self.assertEqual(rows, [6])
            self.assertEqual(calls, [3, 2])
            self.assertEqual((root / "line-2.png").read_bytes(), b"retry.json")
            self.assertEqual((root / "line-5.png").read_bytes(), b"lines.json")
