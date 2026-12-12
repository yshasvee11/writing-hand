import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw, ImageFont

from app import create_app


class EnrollmentRoutes(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.client = create_app(Path(tmp.name) / "studio.db").test_client()
        token = re.search(r'name="studio-token" content="([^"]+)"', self.client.get("/").text)[1]
        self.headers = {"X-Studio-Token": token}
        page = Image.new("RGB", (360, 140), "white")
        draw = ImageDraw.Draw(page)
        draw.text((12, 10), "Hello", font=ImageFont.load_default(size=28), fill="black")
        image = io.BytesIO()
        page.save(image, "PNG")
        self.page = image.getvalue()

    def analyze(self, **options):
        return self.client.post("/enrollment/analyze", headers=self.headers,
                                data={"essay": "Hello", "image": (io.BytesIO(self.page), "page.png"), **options})

    def test_stale_edit_and_save_preserve_latest_review(self):
        created = self.analyze()
        self.assertEqual(created.status_code, 201)
        prefix = "/enrollment/" + created.json["draft"]
        analysis = created.json["analysis"]
        line = analysis["lines"][0]
        first = analysis["revision"]
        correction = {"revision": first, "operations": [{"op": "confirm", "line": line["id"],
                      "words": [{"word": "Hello", "box": line["box"]}]}]}
        response = self.client.post(prefix + "/review", json=correction, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.post(prefix + "/review", json=correction, headers=self.headers).status_code, 409)
        form = {"revision": first, "name": "Fixture", "consent": "yes"}
        self.assertEqual(self.client.post(prefix + "/save", data=form, headers=self.headers).status_code, 409)
        form["revision"] = response.json["analysis"]["revision"]
        saved = self.client.post(prefix + "/save", data=form, headers=self.headers)
        self.assertEqual(saved.status_code, 201, saved.text)
        self.assertEqual(self.client.post(prefix + "/save", data=form, headers=self.headers).status_code, 404)

    def test_failed_ocr_can_retry_with_geometry(self):
        with patch.dict(os.environ, {"WRITING_HAND_OCR_COMMAND": json.dumps([sys.executable, "-c", "raise SystemExit(1)"])}):
            failed = self.analyze(ocr="yes")
        self.assertEqual(failed.status_code, 400)
        self.assertIn("retry", failed.json["error"])
        self.assertEqual(self.analyze().status_code, 201)
