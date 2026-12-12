import unittest
from io import BytesIO

from PIL import Image, ImageDraw, ImageFont

from writing_hand_enrollment.analysis import analyze_page
from writing_hand_enrollment.review import (
    RevisionConflict,
    apply_corrections,
    export_confirmed_words,
)


def fixture():
    image = Image.new("RGB", (360, 140), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=28)
    draw.text((12, 10), "Hello", font=font, fill="black")
    draw.text((12, 80), "Again", font=font, fill="black")
    encoded = BytesIO()
    image.save(encoded, "PNG")
    return image, analyze_page(encoded.getvalue(), "Hello\nAgain")


class EnrollmentReviewTests(unittest.TestCase):
    def test_confirmation_and_revisions(self):
        image, original = fixture()
        assert len(original["lines"]) == 2
        assert export_confirmed_words(image, original, 1) == []
        first = original["lines"][0]
        words = [{"word": "Hello", "box": first["box"]}]
        reviewed = apply_corrections(
            original, 1, [{"op": "confirm", "line": first["id"], "words": words}]
        )
        assert export_confirmed_words(image, reviewed, 2) == words
        assert not first.get("confirmed")
        with self.assertRaises(RevisionConflict):
            apply_corrections(reviewed, 1, [{"op": "ignore", "line": 0}])
        with self.assertRaises(RevisionConflict):
            export_confirmed_words(image, reviewed, 1)
        ignored = apply_corrections(reviewed, 2, [{"op": "ignore", "line": 0}])
        assert export_confirmed_words(image, ignored, 3) == []
        edited = apply_corrections(
            reviewed, 2, [{"op": "edit", "line": 0, "span": [0, 5]}]
        )
        assert export_confirmed_words(image, edited, 3) == []

    def test_merge_split_and_atomic_validation(self):
        _image, original = fixture()
        merged = apply_corrections(original, 1, [{"op": "merge", "line": 0}])
        cut = original["lines"][0]["box"][3] + 2
        split = apply_corrections(
            merged, 2, [{"op": "split", "line": 0, "boundary": cut, "offset": 5}]
        )
        assert [x["text"].strip() for x in split["lines"]] == ["Hello", "Again"]
        assert len({x["id"] for x in split["lines"]}) == 2
        for action in [
            {"op": "edit", "line": 0, "box": [-1, 0, 20, 30]},
            {"op": "split", "line": 0, "boundary": 140, "offset": 2},
            {
                "op": "confirm",
                "line": 0,
                "words": [{"word": "Again", "box": [0, 0, 360, 140]}],
            },
            {"op": "edit", "line": 0, "span": [6, 11]},
        ]:
            with self.assertRaises(ValueError):
                apply_corrections(original, 1, [action])
        assert len(original["lines"]) == 2 and original["revision"] == 1
        with self.assertRaises(ValueError):
            export_confirmed_words(Image.new("L", (1, 1)), original, 1)

    def test_rejected_batch_preserves_first_edit(self):
        _, page = fixture()
        with self.assertRaises(ValueError):
            apply_corrections(
                page,
                1,
                [{"op": "ignore", "line": 0}, {"op": "delete", "line": "absent"}],
            )
        assert not page["lines"][0].get("ignored")
