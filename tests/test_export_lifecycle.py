import json
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from PIL import Image

from app import create_app
from writing_hand.handwriting_store import connect


class ExportLifecycle(unittest.TestCase):
    def test_cancel_and_retry_then_download(self):
        with tempfile.TemporaryDirectory() as name:
            folder = Path(name)
            db_path = folder / "studio.db"
            client = create_app(db_path).test_client()
            token = re.search(r'name="studio-token" content="([^"]+)', client.get("/").text)[1]
            headers = {"X-Studio-Token": token}
            png = folder / "ref.png"
            Image.new("RGB", (12, 8), "white").save(png)
            with connect(db_path) as db:
                db.execute("INSERT INTO profiles VALUES ('test','test','Hello')")
                db.execute("INSERT INTO samples VALUES ('test','Hello',?)", (png.read_bytes(),))
            marker = folder / "ready"
            worker = folder / "worker.py"
            worker.write_text(
                "import json, pathlib, shutil, sys, time\n"
                "marker = pathlib.Path(sys.argv[1])\n"
                "if not marker.exists():\n"
                "    marker.touch()\n"
                "    time.sleep(30)\n"
                "for line in json.loads(pathlib.Path(sys.argv[-1]).read_text()):\n"
                "    shutil.copyfile(line['reference'], line['output'])\n"
            )
            def wait_for(predicate):
                for _ in range(200):
                    if predicate():
                        return
                    time.sleep(.05)
                self.fail("Export did not reach expected state")
            config = {"WRITING_HAND_DIFFBRUSH_COMMAND": json.dumps([sys.executable, str(worker), str(marker)]),
                      "WRITING_HAND_OCR_COMMAND": ""}
            with patch.dict("os.environ", config):
                path = "/profiles/test/exports"
                created = client.post(path, headers=headers, data={"engine": "diffbrush", "text": "Hello", "format": "png"})
                self.assertEqual(created.status_code, 202)
                first = path + "/" + created.json["job"]
                wait_for(marker.exists)
                self.assertEqual(client.post(first+"/cancel",headers=headers).status_code,200)
                wait_for(lambda: client.get(first).json["state"] == "cancelled")
                retry = client.post(first+"/retry",headers=headers)
                self.assertEqual(retry.status_code,202)
                second = path + "/" + retry.json["job"]
                wait_for(lambda: client.get(second).json["state"] == "ready")
                self.assertTrue(client.get(second+"/file").data.startswith(b"\x89PNG"))
