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

    def test_quality_ranks_content_before_style_and_retains_best_candidate(self):
        from PIL import Image, ImageDraw
        from writing_hand.verification import render_quality
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            reference = folder / "ref.png"
            im = Image.new("L", (200,64), "white")
            ImageDraw.Draw(im).line((4,45,160,20), fill="black", width=4)
            im.save(reference)
            manifest = folder / "lines.json"
            destination = folder / "line-4.png"
            items = [{"reference":str(reference),"output":str(destination),"text":"target"}]
            manifest.write_text(json.dumps(items))
            calls = []
            def generate(args, **kwargs):
                batch = json.loads(Path(args[-1]).read_text())
                calls.append(int(args[args.index("--steps")+1]))
                for item in batch:
                    copy = im.copy()
                    copy.putpixel((0,0), len(calls))
                    copy.save(item["output"])
            readings = [["target target"],["target"],["wrong"],["wrong"]]
            with patch("writing_hand.verification.run_worker", side_effect=generate), patch(
                    "writing_hand.verification._recognize", side_effect=readings):
                self.assertEqual(render_quality(["worker"],manifest,items,["ocr"]), [])
            self.assertEqual(calls, [50,15,15,50])
            with Image.open(destination) as winner:
                self.assertEqual(winner.getpixel((0,0)), 2)

    def test_other_model_can_win_without_being_overwritten_by_later_passes(self):
        from PIL import Image, ImageDraw
        from writing_hand.verification import render_quality

        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            reference = folder / "reference.png"
            im = Image.new("L", (160, 64), "white")
            ImageDraw.Draw(im).line((5, 35, 100, 20), fill="black", width=3)
            im.save(reference)
            output = folder / "line-0.png"
            items = [{"text": "Hello", "reference_text": "My sample", "reference": str(reference),
                      "output": str(output)}]
            manifest = folder / "lines.json"
            manifest.write_text(json.dumps(items))

            def worker(args, **kwargs):
                for item in json.loads(Path(args[-1]).read_text()):
                    self.assertEqual(item["reference_text"], "My sample")
                    candidate = im.copy()
                    candidate.putpixel((0, 0), 20 if args[0] == "eruku" else 30)
                    candidate.save(item["output"])

            with patch("writing_hand.verification.run_worker", side_effect=worker), patch(
                "writing_hand.verification._recognize", side_effect=[["Help"], ["Hello"], ["Help"], ["Hullo"]]
            ):
                self.assertEqual(render_quality(["diffbrush"], manifest, items, ["ocr"],
                                                alternate_command=["eruku"]), [])
            with Image.open(output) as selected:
                self.assertEqual(selected.getpixel((0, 0)), 20)

    def test_quality_keeps_a_confirmed_line_without_regenerating_it(self):
        from io import BytesIO
        from unittest.mock import patch
        from PIL import Image
        from app import neural_pages

        stream = BytesIO()
        Image.new("L", (128, 32), 85).save(stream, "PNG")
        line = stream.getvalue()
        with patch("writing_hand.verification.render_quality", side_effect=AssertionError("unexpected inference")):
            pages, _ = neural_pages('["worker"]', "Hello there", {"Hello":line}, "png",
                                    quality=True, reference_lines=[("Hello there", line)])
        self.assertEqual(pages[0].getpixel((90,90)), (85,85,85))

class PassageQuality(unittest.TestCase):
    def test_original_wrapping_and_blank_rows(self):
        from app import passage_lines
        paragraph = " ".join(["word"] * 17)
        lines = passage_lines(paragraph + "\n\nEnd")
        self.assertEqual(lines[-2:], ["", "End"])
        self.assertEqual(" ".join(lines[:-2]), paragraph)
        self.assertEqual(list(map(len, lines[:-2])), [59, 24])

    def test_long_words_and_existing_document_limits(self):
        from app import passage_lines
        self.assertEqual("".join(passage_lines("x" * 100)), "x" * 100)
        self.assertLessEqual(len(passage_lines("word " * 240)), 22)
        self.assertLessEqual(len(passage_lines("word " * 800)), 96)
        with self.assertRaises(ValueError):
            passage_lines("word\n" * 97)

    def test_feedback_retry_uses_observed_excess_at_any_length(self):
        from writing_hand.verification import candidate_width, FEEDBACK_SEED
        for text in ("Room 204", "Please bring two blue notebooks to class at 9:30."):
            for reading in (text, text + " .", text[:-3], ""):
                self.assertIsNone(candidate_width(text, FEEDBACK_SEED, reading))
            self.assertEqual(candidate_width(text, FEEDBACK_SEED, text + " " + text), 512)
        self.assertEqual(candidate_width("a" * 40, FEEDBACK_SEED, "a" * 42), 960)
        self.assertIsNone(candidate_width("?!", FEEDBACK_SEED, "noise"))

    def test_word_tiebreak(self):
        from writing_hand.verification import candidate_rank
        with patch("writing_hand.verification._style_difference", side_effect=[1, 0]):
            self.assertLess(candidate_rank("one two", "one too", None, None),
                            candidate_rank("one two", "onetwo", None, None))
