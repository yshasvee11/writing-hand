import io
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from app import create_app


class StudioWorkflow(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.client = create_app(Path(self.directory.name) / "studio.db").test_client()
        html = self.client.get("/").data.decode()
        self.headers = {
            "X-Studio-Token": re.search(r'name="studio-token" content="([^"]+)"', html)[
                1
            ]
        }

    def enroll(self):
        page = Image.new("RGB", (200, 50), "white")
        ImageDraw.Draw(page).text((5, 5), "Hello", fill="black")
        blob = io.BytesIO()
        page.save(blob, "PNG")
        blob.seek(0)
        result = self.client.post(
            "/profiles",
            headers=self.headers,
            data={
                "name": "Alice",
                "essay": "Hello world",
                "consent": "yes",
                "regions": json.dumps([{"word": "Hello", "box": [0, 0, 55, 30]}]),
                "image": (blob, "sample.png"),
            },
        )
        self.assertEqual(result.status_code, 201, result.data)
        return "/profiles/" + result.json["profile"]

    def test_export_colab_without_local_models(self):
        path = self.enroll() + "/notebook"
        response = self.client.post(path, headers=self.headers, data={"text": "A new line"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.mimetype, "application/x-ipynb+json")
        self.assertIn("writing-hand.ipynb", response.headers["Content-Disposition"])
        self.assertEqual(json.loads(response.data)["metadata"]["accelerator"], "GPU")
        self.assertEqual(self.client.post(path, headers=self.headers, data={"text": ""}).status_code, 400)

    def test_enroll_render_reopen_delete(self):
        path = self.enroll()
        self.assertIn(b"Alice", self.client.get("/").data)
        for fmt, prefix in [("png", b"\x89PNG"), ("pdf", b"%PDF")]:
            response = self.client.post(
                path + "/render",
                headers=self.headers,
                data={"text": "Hello unseen", "format": fmt},
            )
            self.assertEqual(response.status_code, 200)
            self.assertTrue(response.data.startswith(prefix))
            self.assertEqual(response.headers["X-Printed-Word-Types"], "1")
        self.assertEqual(self.client.post(path + "/delete").status_code, 403)
        self.assertEqual(
            self.client.post(path + "/delete", headers=self.headers).status_code, 204
        )
        self.assertEqual(
            self.client.post(path + "/render", headers=self.headers).status_code, 404
        )

    def test_worker_boundary(self):
        path = self.enroll()
        script = "import json,sys; x=json.load(sys.stdin); print(json.dumps({'text':x['text']+' '+x['examples'][0]}))"
        with patch.dict(
            os.environ,
            {
                "WRITING_HAND_REWRITE_COMMAND": json.dumps(
                    [sys.executable, "-c", script]
                )
            },
        ):
            response = self.client.post(
                path + "/rewrite", headers=self.headers, data={"text": "Test"}
            )
            self.assertEqual(response.json, {"text": "Test Hello world"})

    def test_diffbrush_command_and_contention(self):
        from app import WORKER_SLOT

        path = self.enroll()
        script = "import sys,shutil,json; from pathlib import Path; items=json.loads(Path(sys.argv[-1]).read_text()); [shutil.copyfile(item['reference'],item['output']) for item in items]"
        with patch.dict(
            os.environ,
            {
                "WRITING_HAND_DIFFBRUSH_COMMAND": json.dumps(
                    [sys.executable, "-c", script]
                )
            },
        ):
            data = {"text": "Hello", "engine": "diffbrush", "format": "png"}
            with WORKER_SLOT:
                response = self.client.post(
                    path + "/render", headers=self.headers, data=data
                )
                self.assertEqual(response.status_code, 429)
            response = self.client.post(
                path + "/render", headers=self.headers, data=data
            )
            self.assertEqual(response.status_code, 200, response.data[:120])
            self.assertTrue(response.data.startswith(b"\x89PNG"))

            data["text"] = "Hello\n" * 22 + "Hello"
            response = self.client.post(
                path + "/render", headers=self.headers, data=data
            )
            self.assertEqual(response.status_code, 400)
            data["format"] = "pdf"
            response = self.client.post(
                path + "/render", headers=self.headers, data=data
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"/Count 2", response.data)

    def test_excessive_blank_pages(self):
        path = self.enroll()
        response = self.client.post(
            path + "/render",
            headers=self.headers,
            data={"text": "Hello" + "\n" * 500 + "end"},
        )
        self.assertEqual(response.status_code, 400)
