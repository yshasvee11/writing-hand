import importlib.util
import zipfile
from io import BytesIO
from PIL import Image

spec = importlib.util.spec_from_file_location("layout", work / "writing_hand/layout.py")
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)
cache = work / "recovery"
if SAVE_TO_DRIVE and any(r.get("image") and not r["genuine"] for r in job["rows"]):
    from google.colab import drive

    drive.mount("/content/drive")
    cache = Path("/content/drive/MyDrive/Writing Hand/Line recovery")
cache.mkdir(parents=True, exist_ok=True)


def restore(item):
    data = json.loads(Path(item["checkpoint"]).read_text())
    winner = data["candidates"][0]
    raw = base64.b64decode(winner["image"])
    if data["key"] != item["key"] or hashlib.sha256(raw).hexdigest() != data["digest"]:
        raise ValueError("Changed checkpoint")
    with Image.open(BytesIO(raw)) as im:
        im.verify()
    return raw, winner["reading"]


items, pending, review = [], {}, []
images = [None] * len(job["rows"])
for i, row in enumerate(job["rows"]):
    if not row.get("image"):
        continue
    raw = base64.b64decode(job["images"][row["image"]])
    if hashlib.sha256(raw).hexdigest() != row["image"]:
        raise ValueError("Changed reference")
    if row["genuine"]:
        images[i] = raw
        continue
    reference = work / (row["image"] + ".png")
    reference.write_bytes(raw)
    key = hashlib.sha256(
        json.dumps(
            ["diffbrush-da9addc-ed0d6059-v3", row["id"], row["text"], row["image"]]
        ).encode()
    ).hexdigest()
    item = dict(
        text=row["text"],
        reference=str(reference),
        output=str(work / f"line-{i}.png"),
        key=key,
        checkpoint=str(cache / (key + ".json")),
        quality=True,
        seed_offset=int(row["id"][:7], 16),
    )
    pending[i] = item
    try:
        restore(item)
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        items.append(item)
if items:
    if not (work / "models.ready").is_file():
        setup_models()
        (work / "models.ready").touch()
    manifest = work / "lines.json"
    manifest.write_text(json.dumps(items))
    run(
        runtime_python,
        work / "scripts/diffbrush/session.py",
        "--device",
        "cuda",
        "--upstream",
        upstream,
        "--manifest",
        manifest,
    )
readings = {}
for i, item in pending.items():
    images[i], reading = restore(item)
    readings[i + 1] = reading
    if reading != item["text"]:
        review.append(i + 1)

pages, placements = layout.compose(job["rows"], images, job["style"], job["page_size"])
comparison, _ = layout.compose(
    job["rows"], images, dict(job["style"], personal=False), job["page_size"]
)

pdf = work / "writing-hand.pdf"
pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=150)
archive = work / "writing-hand-results.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
    bundle.write(pdf, pdf.name)
    for i, page in enumerate(pages, 1):
        path = work / f"page-{i:03}.png"
        page.save(path)
        bundle.write(path, path.name)
    if job["style"]["personal"]:
        for i, page in enumerate(comparison, 1):
            path = work / f"grid-{i:03}.png"
            page.save(path)
            bundle.write(path, path.name)
    bundle.writestr(
        "review.json",
        json.dumps(
            dict(
                lines_to_review=review,
                readings=readings,
                placements=placements,
                rows=job["rows"],
                style=job["style"],
            ),
            indent=2,
        ),
    )
if SAVE_TO_DRIVE and pending:
    import shutil

    document_key = hashlib.sha256(json.dumps(job["rows"]).encode()).hexdigest()[:16]
    result_path = cache.parent / f"passage-{document_key}.zip"
    shutil.copyfile(archive, result_path)
    print("Final archive saved to", result_path)
print(f"Created {len(pages)} page(s). Lines flagged for visual review: {review}")
