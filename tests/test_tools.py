import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import create_app
from writing_hand import tools


class StudioTools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.client = create_app(root / "db").test_client()
        override = patch.object(tools, "ROOT", root)
        override.start()
        self.addCleanup(override.stop)
        self.inputs = root / "outputs/cvl/inputs.json"

    def test_workflow_destinations(self):
        response = self.client.get("/api/capabilities").get_json()
        self.assertFalse(response["cvl_inputs"])
        hub = self.client.get("/tools").text
        self.assertIn("No local evaluation reports", hub)
        for workflow in response["workflows"]:
            self.assertIn(workflow["title"], hub)
            self.assertEqual(self.client.get(workflow["url"]).status_code, 200)
        self.assertIn('value="ipynb" selected', self.client.get("/?tool=colab").text)
        self.assertNotIn('value="ipynb" selected', self.client.get("/").text)

    def test_private_export(self):
        url = "/tools/evaluation"
        token = re.search(
            'name="studio-token" content="([^"]+)', self.client.get("/tools").text
        )[1]
        headers = {"X-Studio-Token": token}
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertEqual(self.client.post(url, headers=headers).status_code, 400)
        self.inputs.parent.mkdir(parents=True)
        self.inputs.write_text(
            json.dumps({"cases": [{"writer": "private-writer"}], "images": {}})
        )
        self.assertNotIn("private-writer", self.client.get("/tools").text)
        self.assertNotIn("private-writer", self.client.get("/api/capabilities").text)
        response = self.client.post(url, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.data)["nbformat"], 4)
        self.assertIn("attachment", response.headers["Content-Disposition"])
