# Personal pages and recovery

## Make a first page

1. Start the studio with `./scripts/start-studio.ps1`. Choose a new writer or use **Add page to writer**. Upload an upright, uncropped, evenly lit sheet with its transcript. A close crop teaches misleading margins. Use pages with comparable proportions and the same pen.
2. Choose **Detect lines and align transcript**. Correct the boxes and labels, ignore printed matter, and mark paragraph starts, headings and lists. The orange guides estimate baselines. Confirm all useful lines. Two body lines can supply basic spacing. Several body lines and marked starts are needed to estimate variation and indentation. Manual word crops alone have no baseline information.
3. Enable **Keep a local page image** only if you want to see the underlying scan after enrollment. Otherwise the studio retains confirmed crops, transcription and coordinates. Measurements use the oriented source. Previous profiles remain usable and gain a legacy sheet when you add a page.
4. Enter approved English prose. Use a blank line between paragraphs. The model accepts up to 61 characters per request and the studio accepts 4,000 characters and 96 rows. The regular mode retains typed breaks and existing chunking. **Natural flow** uses estimated widths and whole words within each typed line. An oversized word may need an explicit break.
5. Choose **Compare pages & review lines**. This uses one set of ink for the original grid and personal page. Swipe the comparison on narrow screens. Both views use the chosen line breaks. When natural flow is enabled the grid in that comparison also uses the new breaks. Select **Personal page** before enabling natural flow. Check the printed fallback list when using word samples.
6. Check each rendered line, especially names, times, numbers and punctuation. A matching OCR reading can still miss a defect. Select **Edit approved text** to correct wording. For generated lines, **Keep & lock** protects a line and **Regenerate line** changes its seed. The combined worker also exposes available alternate readings and crops. Unlock affected lines before changing their text, reference or model settings.
7. Adjust page settings and compare again. Margins, spacing and height are given in pixels at 1240 × 1754. Measured values are bounded for safety. Defaults apply to missing measurements. The composer shares scale within a paragraph and may reduce it for fit. White and ruled paper are available. A fixed synthetic handwriting label remains on every page. Choose PNG for one page or PDF for multiple pages.

## What gets saved

The latest local draft, its source spans and page positions live in the studio SQLite database. Each cached neural line is scoped to a writer and includes a reference digest, model configuration, candidate settings, recognition data and image checksum. After a restart, select the writer, click **Restore last draft**, then compare or export. A changed setting that moves ink without changing text or reference reuses the cache. Two identical lines are distinguished by occurrence. Inserting another identical line before them can change their association.

**Clear draft and cached ink** removes local renders. Adding or removing a sheet rebuilds the profile and clears old renders and the draft. Profile deletion cascades to the associated tables. This does not delete downloaded exports, backups, notebooks or Drive copies. Use the same local protection for the database as for the source images.

The Windows launcher detects the combined Python environment at `outputs/cvl/env/Scripts/python.exe` when the bundled DiffBrush and TrOCR workers are available. To select a different combined environment, set `WRITING_HAND_SESSION_COMMAND` to a JSON array containing the Python executable and `scripts/diffbrush/session.py`. It needs both models and their dependencies. Model loading happens once per job. A new seed is used only for the requested retry. With separately configured legacy workers the original batch path remains available, with cache commits after the batch finishes. Change `WRITING_HAND_MODEL_REVISION` if you replace a model in place.

The Colab GPU option generates a **new job** using the quality preset. It includes the text, selected crops and layout parameters. Local locks and generated alternatives stay on the laptop. When running the notebook, Drive recovery is enabled by default for generated lines. Grant access to use it or set `SAVE_TO_DRIVE = False` in the first cell for temporary storage. Resume by running all cells from the same notebook and Drive account. Completed lines are verified before model setup. The final ZIP includes the PDF, PNG pages, review data and a grid comparison for personal pages. Recomposition can replace the result ZIP for the same passage. Keep a separate copy of variants you want to compare.

## Evaluation on this machine

The [roadmap](NATURAL_HANDWRITING_ROADMAP.md) remains the research plan. The following are measurements from separate experiments.

### Placement on previously unseen pages

The first ten writers exposed two overflow failures. After changing the scaling policy those ten passed. A second group of ten writers, disjoint from the first group, supplied 71 lines across ten page pairs. Style measurements came from CVL sheet 1. Sheet 2 supplied the held-out geometry and the same real line bitmaps to each compositor. No line generation was involved in this test. The table gives mean absolute errors in normalized page pixels.

| Measurement | Original grid | Personal page | Real sheet 1 vs 2 |
| --- | ---: | ---: | ---: |
| Left margin | 110.21 | 12.91 | 12.95 |
| Top of first line | 418.40 | 35.76 | 47.13 |
| Baseline interval | 7.79 | 0.88 | 0.72 |
| Line height | 9.86 | 8.99 | 5.84 |
| Right edge variation | 34.01 | 31.34 | 63.48 |

All ten pairs fit. The 95% paired bootstrap intervals for height and right-edge differences included zero. CVL sheets have a printed header, so the large first-line shift reflects this particular form. The held-out test measures the ability to recover that layout. The grid uses its line-box bottom as a baseline proxy. HTR-VT reported one net additional character edit after personal composition across 2,743 target characters. Eleven lines scored worse, twelve better. The grid left OCR edits unchanged. Review the per-line changes even if the aggregate is small.

### Earlier Colab generation

The 311 previously saved outputs span 281 writers. The original selection recognizer measured 5.95% character error and 14.54% word error on the selected outputs. The independent HTR-VT run measured 8.84% and 26.51% on those same outputs and 13.32% and 41.01% on the matching real crops. CVL word labels omit marks visible on some scans. Recognition on this dataset is an imperfect proxy for human transcription.

An experimental DiffusionPen word encoder averaged embeddings of overlapping windows. In a gallery of 281 writers, top-1 retrieval was 34.08% for real lines and 4.82% for generated lines. This is a diagnostic of the earlier run. The model was trained on words, and content, crop and paper differences can affect the score. It does not select candidates. No identity percentage or accuracy improvement for the new generator follows from this experiment.

### Four-line CPU demonstration

CVL writer 0510 supplied a real sheet and reviewed word crops. The new two-paragraph passage includes a time. The demo used Fast preview, a manual 55-pixel indent and 43-pixel target ink height. Reference words were “Triangles” and “straight”. An independent HTR-VT check across 121 characters found 29 edits with fixed-width retries, 11 with adaptive retries, and 94 with the existing Eruku adapter on the same prompts and reference crops. The adaptive output removed repeated words in this example but still added dots. Candidate selection used TrOCR. This was a development example with a single writer. Keep the alternative backend disabled by default.

To compare other pairs, pass a JSON list with text, reference, baseline and output fields to `scripts/cvl/paired.py`. The final three fields are file paths. Supply a second positional path for the JSON report and optionally `--labels Left Right` for a comparison image.

## Reproducing the experiments

The local evaluation environment uses PyTorch, Pillow, NumPy, torchvision and timm 1.0.15. The evaluator loads [HTR-VT](https://github.com/Intellindust-AI-Lab/HTR-VT/tree/649ce7feca3ba55787498b0e1f4c48a38d403e07) from `outputs/htr-vt`, [English community weights](https://huggingface.co/Mir0da/HTR-VT-english/tree/e2f2137900735f0d611d931a47879ab25fe6cf7a) from `weights/evaluation/htr.pth` and the [DiffusionPen IAM triplet encoder](https://huggingface.co/konnik/DiffusionPen/tree/5636a68365001435ec76553114313c22c6f1ca07/style_models) from `weights/evaluation/style.pth`. Both hashes are checked on load. No weights or CVL scans are committed.

Run in PowerShell from the project root, with the CVL inputs and downloaded result folder in place. Use a fresh output directory for each study.

```powershell
outputs/cvl/env/Scripts/python.exe scripts/cvl/independent.py
outputs/cvl/env/Scripts/python.exe scripts/cvl/pages.py --skip 10 --count 10 --ocr --output outputs/new-page-study
.venv/Scripts/python.exe scripts/cvl/ratings.py outputs/new-page-study outputs/new-page-study/ratings.csv
```

Give reviewers only the numbered pair folders and a copy of the blank ratings file. Keep the key separate. Enter A, B or tie for resemblance, legibility and preference. The ratings command accepts multiple CSV files and averages within each writer before bootstrapping. There are no human votes yet.

The [paragraph pilot](../scripts/paragraph_pilot.py) prepares a 768 × 768 reference and a fixed multi-line prompt. Use a clean reference containing handwriting alone. The optional GPU execution path targets the [Mayr sampler](https://github.com/M4rt1nM4yr/paragraph_handwriting_imitation_ldm/tree/3e405a6f1e229d3e868362143d1ad351b78c4147). Use its isolated environment, a trusted compatible checkpoint and a separately verified SHA-256. The upstream loader deserializes model objects. Run the adapter with positional arguments for the style image, text file and a new output folder. Add `--checkpoint` and `--sha256` for inference. Only input preparation was verified here. The CUDA sampler, checkpoint compatibility, memory use, human comparisons, fine-tuning and other writing systems remain research work.
