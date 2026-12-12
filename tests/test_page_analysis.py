import io
import unittest

from PIL import Image, ImageDraw

from writing_hand_enrollment import analyze_page


def fixture(lines=2):
    image = Image.new("RGB", (200, 100), "white")
    draw = ImageDraw.Draw(image)
    for i in range(lines):
        y = 10 + i * 30
        for x in (8, 45, 82):
            draw.rectangle((x, y, x + 12, y + 8), fill="black")
    stream = io.BytesIO()
    image.save(stream, "PNG")
    return stream.getvalue()


class PageAnalysisTests(unittest.TestCase):
    def test_original_offsets_and_deterministic_geometry(self):
        page = fixture()
        transcript = "  Alpha, beta gamma.\r\n  Alpha, beta gamma."
        manifest = analyze_page(page, transcript)
        self.assertEqual(manifest, analyze_page(page, transcript))
        self.assertEqual([line["span"] for line in manifest["lines"]], [[2, 20], [24, 42]])
        self.assertEqual(manifest["lines"][1]["word_boxes"][1], [45, 40, 58, 49])
        self.assertTrue(all(line["needs_review"] for line in manifest["lines"]))

    def test_alignment_uses_recognition_for_unequal_lengths(self):
        readings = iter(["one", "two three four five six"])
        result = analyze_page(fixture(), "one two three four five six",
                              recognizer=lambda image: next(readings))
        self.assertEqual([line["text"] for line in result["lines"]],
                         ["one", "two three four five six"])
        self.assertEqual(result["lines"][0]["confidence"], 1.)
        self.assertTrue(result["lines"][0]["alternate_spans"])

    def test_empty_and_unreadable_are_explicit(self):
        self.assertTrue(analyze_page(fixture(0), "")["warnings"])
        with self.assertRaises(ValueError):
            analyze_page(b"invalid", "words")

    def test_recognizer_exception_keeps_review_available(self):
        def unavailable(image):
            raise RuntimeError("Unavailable")
        result = analyze_page(fixture(), "first\nsecond", recognizer=unavailable)
        self.assertEqual(len(result["lines"]), 2)
        self.assertTrue(any("Recognition unavailable" in warning for warning in result["warnings"]))

    def test_exif_coordinates_and_gray_ink(self):
        upright = Image.open(io.BytesIO(fixture())).convert("L")
        sideways = upright.transpose(Image.Transpose.ROTATE_90)
        exif = Image.Exif()
        exif[274] = 6
        stream = io.BytesIO()
        sideways.save(stream, "JPEG", exif=exif)
        manifest = analyze_page(stream.getvalue(), "One two three\nFour five six")
        self.assertEqual((manifest["width"], manifest["height"]), (200, 100))
        self.assertEqual(len(manifest["lines"]), 2)
        self.assertLessEqual(abs(manifest["lines"][0]["box"][0] - 8), 2)

    def test_modest_skew_recovers_two_lines(self):
        page = Image.open(io.BytesIO(fixture())).rotate(5, fillcolor="white", expand=True)
        stream = io.BytesIO()
        page.save(stream, "PNG")
        analyzed = analyze_page(stream.getvalue(), "A B C\nD E F")
        self.assertEqual(len(analyzed["lines"]), 2)
        for item in analyzed["lines"]:
            left, top, right, bottom = item["box"]
            self.assertTrue(all(left <= x1 < x2 <= right and top <= y1 < y2 <= bottom
                                for x1, y1, x2, y2 in item["word_boxes"]))

    def test_light_ink_on_sloping_background_and_close_lines(self):
        gradient = Image.linear_gradient("L").resize((220, 100)).point(lambda x: 130 + x // 3)
        draw = ImageDraw.Draw(gradient)
        for y in (30, 43):
            for x in (20, 60):
                draw.rectangle((x, y, x + 12, y + 7), fill=80)
        stream = io.BytesIO()
        gradient.save(stream, "PNG")
        lines = analyze_page(stream.getvalue(), "one two\nthree four")["lines"]
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0]["box"], [20, 30, 73, 38])
        self.assertEqual(lines[1]["box"], [20, 43, 73, 51])

    def test_missing_and_repeated_words_keep_observation_and_original_spans(self):
        readings = iter(["blue blue", "green"])
        transcript = "blue blue missing green"
        manifest = analyze_page(fixture(), transcript, recognizer=lambda _: next(readings))
        for line in manifest["lines"]:
            self.assertEqual(line["text"], transcript[slice(*line["span"])])
            self.assertTrue(line["needs_review"])
        self.assertLessEqual(manifest["lines"][0]["span"][1], manifest["lines"][1]["span"][0])
        self.assertEqual(manifest["lines"][0]["recognized_text"], "blue blue")
        self.assertTrue(manifest["unmatched_spans"] or any(
            line["warnings"] for line in manifest["lines"]))
