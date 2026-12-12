import unittest
from io import BytesIO

from PIL import Image, ImageDraw

from writing_hand import glyph_renderer as renderer


class WriterGlyphTests(unittest.TestCase):
    def test_blank_template_rejected(self):
        with self.assertRaisesRegex(ValueError, "No dark handwriting"):
            renderer.extract_atlas(renderer.template_png())

    def test_recombines_calibration_into_unseen_text_and_rejects_missing_glyph(self):
        sheet = Image.open(BytesIO(renderer.template_png())).copy()
        draw = ImageDraw.Draw(sheet)
        for index in (0, 1):
            x = index * renderer.CELL + 15
            draw.line((x, renderer.HEADER + 45, x + 20, renderer.HEADER + 75), fill="black", width=3)
        atlas = renderer.extract_atlas(renderer._png(sheet))
        pages = renderer.render_page(atlas, "abba\n" * 30)
        self.assertEqual(len(pages), 2)
        self.assertLess(pages[0].crop((75, 75, 250, 145)).getextrema()[0], 100)
        with self.assertRaisesRegex(ValueError, "Missing handwritten glyphs: c"):
            renderer.render_page(atlas, "abc")
