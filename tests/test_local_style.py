import unittest
from writing_hand.local_style import rewrite, review_warnings


class StyleTests(unittest.TestCase):
    def test_evidence_and_protected_text(self):
        source = 'I am adding color. "color" https://example.org/color'
        self.assertEqual(rewrite(source, ["I'm fond of colour."]), 'I\'m adding colour. "color" https://example.org/color')

    def test_missing_or_tied_evidence(self):
        self.assertEqual(rewrite("I do not agree.", ["Hello."]), "I do not agree.")
        self.assertEqual(rewrite("use colour", ["colour and color"]), "use colour")

    def test_review_flags_quantity_and_uncertainty(self):
        self.assertEqual(len(review_warnings("At 5.", "I think at 6.")), 2)
        self.assertEqual(review_warnings("We do not leave at 5.", "We don't leave at 5."), [])

    def test_omitted_sentence(self):
        text = "We will meet at the station at noon. Bring the blue notebook."
        self.assertIn("A source sentence may be missing.", review_warnings(text, "Bring the blue notebook.")[0])
