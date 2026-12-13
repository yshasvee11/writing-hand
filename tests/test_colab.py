import ast
import io
import json
import tempfile
import unittest
import zipfile
from unittest.mock import patch

from PIL import Image

from writing_hand.colab import build_notebook


class ColabNotebook(unittest.TestCase):
    def test_confirmed_lines_to_download_archive(self):
        image = io.BytesIO()
        Image.new("L", (160, 32), 50).save(image, "PNG")
        line = "It's my writing."
        book = json.loads(build_notebook([line, "", line], {}, [(line, image.getvalue())], 2))
        code = ["".join(cell["source"]) for cell in book["cells"] if cell["cell_type"] == "code"]
        for source in code:
            ast.parse(source)
        with tempfile.TemporaryDirectory() as directory, patch("tempfile.mkdtemp", return_value=directory):
            namespace = {}
            for source in code[:-1]:
                exec(source, namespace)
            self.assertEqual(len(namespace["job"]["images"]), 1)
            with zipfile.ZipFile(namespace["archive"]) as bundle:
                self.assertEqual(set(bundle.namelist()), {"writing-hand.pdf", "page-001.png", "page-002.png", "review.json"})
                self.assertTrue(bundle.read("writing-hand.pdf").startswith(b"%PDF"))
                self.assertEqual(json.loads(bundle.read("review.json"))["lines_to_review"], [])
