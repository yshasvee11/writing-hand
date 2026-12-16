"""Notebook results cell. Can be run directly after the Drive recovery cell."""
from IPython.display import display, Markdown
import pandas as pd
from PIL import Image
from report import metrics

records = list(rows.values())
if not records:
    print("No saved lines yet. Run the model setup and evaluation cells.")
else:
    summary = metrics(records)
    display(Markdown(f"## {len(records)} of {len(cases)} lines saved · {summary['writers']} writers\n"
                     f"**{summary['review_lines']} lines to review** · "
                     f"{summary['blank_lines']} blank outputs · "
                     f"[Open all images and reports in Drive]({folder_url})"))
    table = []
    for key, label in [("first", "First candidate"), ("final", "Selected output"), ("real", "Real CVL line")]:
        table.append({"Image": label, "CER (%) ↓": summary[key + "_cer_pct"],
                      "WER (%) ↓": summary[key + "_wer_pct"],
                      "Exact lines (%) ↑": summary[key + "_exact_pct"]})
    display(pd.DataFrame(table).set_index("Image"))
    display(pd.Series({
        "Mean style distance ↓": summary["mean_style_distance"],
        "Valid style pairs": summary["style_pairs"],
        "Mean render (s)": summary["mean_render_s"],
        "Median render (s)": summary["median_render_s"],
        "95th percentile render (s)": summary["p95_render_s"],
        "Mean evaluation (s)": summary["mean_evaluation_s"],
    }, name="Measured value").to_frame())
    display(Markdown("### Lines with the largest character error rates"))
    for row in sorted(records, key=lambda r: -r["final_char_edits"] / len(r["text"]))[:3]:
        print(f"Writer {row['writer']}   |   {row['case']}   |   "
              f"CER {100 * row['final_char_edits'] / len(row['text']):.1f}%")
        print("Prompt       ", row["text"])
        print("Selected OCR ", row["final_ocr"])
        print("Real OCR     ", row["real_ocr"])
        for label, src in [("Style reference", work / (row["reference"] + ".webp")),
                           ("Generated", io.BytesIO(store.read(row["case"] + ".png"))),
                           ("Held-out handwriting", work / (row["case"] + ".webp"))]:
            print(label)
            with Image.open(src) as im:
                display(im.copy())
