import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from app import create_app
from writing_hand.forms.detect import analyze
from writing_hand.forms.document import export, pages, png
from writing_hand.forms.matching import match, transactions
from writing_hand.handwriting_store import connect


def cell(i, label, **kw):
    return {"id": str(i), "label": label, "kind": "text", **kw}


def receipt(kind, amount, reference):
    return f"{kind} Fee\nPaid: Rs {amount}\nUPI\nUTR: {reference}\nDate: 05/01/2027"


def sample_pdf():
    stream = io.BytesIO()
    pdf = canvas.Canvas(stream, pagesize=(400, 300))
    pdf.drawString(25, 240, "Student name")
    pdf.acroForm.textfield(name="Name", x=125, y=230, width=160, height=30)
    pdf.acroForm.checkbox(name="UPI", x=50, y=150, size=22, checked=False)
    pdf.showPage()
    pdf.drawString(50, 100, "Original text on page two")
    pdf.save()
    return stream.getvalue()


class Matching(unittest.TestCase):
    def test_parse_multiple_payments_and_protect_consent(self):
        fields = [
            cell(0, "Name"),
            cell(1, "Roll No"),
            cell(2, "Programme/Branch"),
            cell(3, "Signature"),
            cell(4, "Scholarship eligibility"),
            cell(5, "UPI", kind="tick"),
        ]
        for number, kind in enumerate(["tuition", "tuition", "hostel", "mess"]):
            for label in ["Amount paid", "Transaction ID", "Payment Date"]:
                fields.append(
                    cell(len(fields), label, category=kind, row="r" + str(number))
                )
        notes = "My name is Mira Rao, my roll number is 024CS and my branch is CSE.\nSignature: Mira\nScholarship eligibility: Yes"
        result = match(
            fields,
            notes,
            [
                ("file " + str(i), receipt(kind, amount, ref))
                for i, (kind, amount, ref) in enumerate(
                    [
                        ("Tuition", "12,500.00", "00012345"),
                        ("Hostel", "500", "TEST0002"),
                        ("Tuition", "625", "UT001234"),
                        ("Mess", "420", "TEST0004"),
                    ]
                )
            ],
        )
        values = {r["id"]: r["value"] for r in result["proposals"]}
        self.assertEqual(
            [values[str(i)] for i in [0, 1, 2, 5]], ["Mira Rao", "024CS", "CSE", "yes"]
        )
        self.assertNotIn("3", values)
        self.assertNotIn("4", values)
        self.assertEqual(
            [values[str(i)] for i in [6, 7, 8, 9, 12, 15]],
            ["12,500.00", "00012345", "05/01/2027", "625", "500", "420"],
        )
        self.assertEqual(result["warnings"], [])

    def test_conflicts_existing_data_and_failed_receipts(self):
        fields = [
            cell(0, "Name"),
            cell(1, "Amount paid", row="a", category="tuition", occupied=True),
            cell(2, "Amount paid", row="b", category="tuition"),
        ]
        result = match(
            fields,
            "Name: First",
            [
                ("other", "Name: Second"),
                ("one", receipt("Tuition", 32, "001122")),
                ("repeat", receipt("Tuition", 32, "001122")),
                ("bad", "Failed\n" + receipt("Tuition", 200, "012312")),
            ],
        )
        self.assertEqual(
            result["proposals"], [{"id": "2", "value": "32", "source": "one"}]
        )
        self.assertEqual(len(result["warnings"]), 3)
        multi = list(
            transactions(
                "Tuition fee: 300 UTR 123456 01/02/2027\nTuition fee: 100 UTR 987654 03/02/2027",
                "test",
            )
        )
        self.assertEqual(len(multi), 2)

    def test_labels_underlines_checkbox_and_partial_table(self):
        image = Image.new("RGB", (1000, 800), "white")
        draw = ImageDraw.Draw(image)
        draw.rectangle((30, 100, 930, 280), outline="black", width=3)
        draw.line((275, 100, 275, 280), fill="black", width=3)
        draw.line((30, 190, 930, 190), fill="black", width=3)
        draw.line((200, 420, 700, 420), fill="black", width=2)
        draw.rectangle((60, 515, 86, 541), outline="black", width=3)

        def word(label, x, y):
            return {"box": [x, y, 110, 24], "x": x + 55, "y": y + 12, "text": label}

        words = [
            word("Name", 45, 130),
            word("Existing entry", 300, 130),
            word("Roll No", 45, 230),
            word("Address", 45, 395),
            word("UPI", 100, 515),
        ]
        with patch("writing_hand.forms.detect.recognize", return_value=words):
            fields = analyze(image, 0)["fields"]
        labels = {f["label"]: f["kind"] for f in fields}
        self.assertNotIn("Name", labels)
        self.assertEqual(labels["Roll No"], "text")
        self.assertEqual(labels["Address"], "text")
        self.assertEqual(labels["UPI"], "tick")


class Forms(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "forms.sqlite"
        self.client = create_app(self.db).test_client()
        token = re.search(
            'name="studio-token" content="([^"]+)', self.client.get("/forms").text
        )[1]
        self.headers = {"X-Studio-Token": token}
        with connect(self.db) as db:
            db.execute("INSERT INTO profiles VALUES ('writer','Alice','Test')")

    def test_profile_encryption_and_deletion(self):
        def call(action, password):
            return self.client.post(
                "/forms/profile/writer",
                json={"action": action, "notes": "Name: Alice", "password": password},
                headers=self.headers,
            )

        self.assertEqual(call("save", "correct passphrase").status_code, 200)
        self.assertEqual(call("load", "wrong passphrase").status_code, 400)
        self.assertEqual(
            call("load", "correct passphrase").json["notes"], "Name: Alice"
        )
        with connect(self.db) as db:
            self.assertNotIn(
                b"Alice", db.execute("SELECT details FROM form_profiles").fetchone()[0]
            )
            db.execute("DELETE FROM profiles WHERE id='writer'")
            self.assertEqual(
                db.execute("SELECT count(*) FROM form_profiles").fetchone()[0], 0
            )

    def test_native_pdf_widget_and_original_text(self):
        raw = sample_pdf()
        (im, fields), _ = list(pages(raw))
        self.assertEqual(len(fields), 2)
        ink = Image.new("RGBA", (100, 24), (15, 45, 149, 255))
        for f in fields:
            f.update(page=0, ink=ink, value="yes" if f["kind"] == "tick" else "Alice")
        fields.append(
            {
                "page": 1,
                "ink": ink,
                "box": [120, 85, 150, 40],
                "kind": "text",
                "value": "Test",
            }
        )
        output = export(raw, fields, "pdf", 0)
        reader = PdfReader(io.BytesIO(output))
        self.assertEqual(len(reader.pages), 2)
        self.assertIn("Original text on page two", reader.pages[1].extract_text())
        self.assertEqual(reader.get_fields()["Name"]["/V"], "Alice")
        self.assertEqual(reader.get_fields()["UPI"]["/V"], "/Yes")
        self.assertNotEqual(
            PdfReader(io.BytesIO(raw)).get_fields()["Name"]["/V"], "Alice"
        )
        (new, _), (second, _) = list(pages(output))
        self.assertNotEqual(im.getpixel((370, 130)), new.getpixel((370, 130)))
        self.assertLess(second.getpixel((155, 102))[0], 80)

    def test_require_approval_and_reject_unreviewed_changes(self):
        source = png(Image.new("RGB", (400, 300), "white"))
        with patch("writing_hand.forms.detect.recognize", return_value=[]):
            result = self.client.post(
                "/forms/analyze",
                headers=self.headers,
                data={"form": (io.BytesIO(source), "blank.png")},
            )
        self.assertEqual(result.status_code, 200)
        field = {
            "label": "Name",
            "page": 0,
            "kind": "text",
            "engine": "print",
            "document": result.json["document"],
            "value": "Alice",
            "box": [25, 25, 170, 42],
        }

        def ink(label):
            return self.client.post(
                "/forms/ink", headers=self.headers, json={**field, "label": label}
            )

        self.assertEqual(ink("Student declaration").status_code, 400)
        self.assertEqual(ink("Signature").status_code, 400)
        field.update(ink("Name").json)

        def submit(approved):
            return self.client.post(
                "/forms/export",
                headers=self.headers,
                data={
                    "form": (io.BytesIO(source), "blank.png"),
                    "entries": (
                        io.BytesIO(json.dumps([field]).encode()),
                        "layers.json",
                    ),
                    "approved": approved,
                    "format": "png",
                },
            )

        self.assertEqual(submit("no").status_code, 400)
        out = submit("yes")
        self.assertEqual(out.status_code, 200, out.data[:140])
        self.assertEqual(
            Image.open(io.BytesIO(out.data)).getpixel((600, 400)), (255, 255, 255)
        )
        field["value"] = "unreviewed"
        self.assertEqual(submit("yes").status_code, 400)

    def test_ocr_discrepancy_needs_review(self):
        data = {
            "label": "Name",
            "page": 0,
            "kind": "text",
            "engine": "neural",
            "value": "Alice",
        }
        with patch(
            "writing_hand.forms.render_entry",
            return_value=(Image.new("RGBA", (40, 40)), "neural", "Alixe"),
        ):
            out = self.client.post("/forms/ink", headers=self.headers, json=data)
        self.assertTrue(out.json["verify"])
