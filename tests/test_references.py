import io

import tempfile
import unittest
from pathlib import Path

from PIL import Image, ImageDraw

from writing_hand.handwriting_store import connect, enroll, initialize
from writing_hand.references import select_reference


def png(image):
    stream = io.BytesIO()
    image.save(stream, "PNG")
    return stream.getvalue()


class WriterReferences(unittest.TestCase):
    def test_reviewed_lines_persist_originals_and_cascade(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "db.sqlite"
            # Existing databases migrate in place at startup.
            with connect(path) as db:
                db.execute(
                    "CREATE TABLE profiles(id TEXT PRIMARY KEY,name TEXT NOT NULL,essay TEXT NOT NULL)"
                )
                db.execute("INSERT INTO profiles VALUES ('old','Old','essay')")
            initialize(path)
            paper = Image.new("RGB", (240, 80), "white")
            ink = ImageDraw.Draw(paper)
            ink.rectangle((10, 15, 80, 42), fill="#282828")
            ink.rectangle((144, 23, 193, 55), fill="#545454")
            regions = [
                {"word": "one", "box": [8, 12, 84, 45]},
                {"word": "two", "box": [142, 10, 196, 58]},
            ]
            line = {"text": "one two", "confirmed": True, "box": [8, 10, 196, 58]}
            profile = enroll(
                path,
                "writer",
                "one two",
                io.BytesIO(png(paper)),
                regions,
                reviewed_lines=[
                    line,
                    dict(line, ignored=True),
                    dict(line, confirmed=False),
                ],
            )
            with connect(path) as db:
                stored = db.execute(
                    "SELECT transcript,image FROM reference_lines WHERE profile=?",
                    (profile,),
                ).fetchall()
                self.assertEqual(len(stored), 1)
                self.assertEqual(stored[0]["transcript"], "one two")
                image = Image.open(io.BytesIO(stored[0]["image"]))
                self.assertEqual(
                    image.tobytes(), paper.crop(line["box"]).convert("L").tobytes()
                )
                db.execute("DELETE FROM profiles WHERE id=?", (profile,))
                self.assertEqual(
                    db.execute("SELECT count(*) FROM reference_lines").fetchone()[0], 0
                )
                self.assertEqual(
                    db.execute("SELECT count(*) FROM profiles").fetchone()[0], 1
                )

    def test_character_and_bigram_selection_and_composite(self):
        a = png(Image.new("L", (30, 12), 90))
        b = png(Image.new("L", (50, 12), 30))
        self.assertEqual(select_reference("moon", {}, [("on mo", a), ("no om", b)]), a)
        raw = select_reference("moon tan", {"moon": a, "tan": b}, [])
        image = Image.open(io.BytesIO(raw))
        self.assertEqual(image.height, 64)
        self.assertGreater(image.width, 100)
        self.assertLess(image.getextrema()[0], 100)
        self.assertEqual(raw, select_reference("moon tan", {"tan": b, "moon": a}, []))
