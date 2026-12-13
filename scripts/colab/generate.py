import importlib.util
import zipfile
from PIL import Image, ImageDraw

spec = importlib.util.spec_from_file_location("quality", work / "writing_hand/verification.py")
quality = importlib.util.module_from_spec(spec)
spec.loader.exec_module(quality)
items = []
for i, row in enumerate(job["rows"]):
    if not row.get("image"):
        continue
    output = work / f"line-{i}.png"
    reference = work / (row["image"] + ".png")
    raw = base64.b64decode(job["images"][row["image"]])
    if row["genuine"]:
        output.write_bytes(raw)
    else:
        reference.write_bytes(raw)
        items.append(dict(reference=str(reference), output=str(output), text=row["text"]))

review = []
if items:
    manifest = work / "lines.json"
    manifest.write_text(json.dumps(items))
    review = quality.render_quality(
        [str(runtime_python), str(work / "scripts/diffbrush/render_line.py"), "--device", "cuda",
         "--weights", str(weights), "--upstream", str(upstream)],
        manifest, items, [str(runtime_python), str(work / "scripts/trocr.py")])

pages = []
for i, row in enumerate(job["rows"]):
    pos = i % job["page_size"]
    if pos == 0:
        page = Image.new("RGB", (1240, 1754), "white")
        pages.append(page)
        ImageDraw.Draw(page).text((80, 1685), f"Synthetic handwriting / page {len(pages)}", fill="#434343")
    if row.get("image"):
        with Image.open(work / f"line-{i}.png") as source:
            ink = source.convert("RGB")
        ink.thumbnail((1080, 64))
        page.paste(ink, (80, 80 + pos * 70))

pdf = work / "writing-hand.pdf"
pages[0].save(pdf, save_all=True, append_images=pages[1:], resolution=150)
archive = work / "writing-hand-results.zip"
with zipfile.ZipFile(archive, "w", zipfile.ZIP_DEFLATED) as bundle:
    bundle.write(pdf, pdf.name)
    for i, page in enumerate(pages, 1):
        path = work / f"page-{i:03}.png"
        page.save(path)
        bundle.write(path, path.name)
    bundle.writestr("review.json", json.dumps({"lines_to_review": review}, indent=2))
print(f"Created {len(pages)} page(s). Lines flagged for visual review: {review}")
