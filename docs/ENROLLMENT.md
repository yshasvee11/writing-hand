# Handwriting enrollment

The enrollment package takes a single-column page and its typed transcript, proposes line and word boxes, and maps lines to transcript spans. A reviewer confirms which word crops the application may use. Images, text and proposed regions stay in the local process unless the caller supplies a recognizer that sends data elsewhere. The default uses image projections, spacing and transcript structure. [Analysis implementation](../writing_hand_enrollment/analysis.py) · [Correction implementation](../writing_hand_enrollment/review.py)

## Run on Windows

Use Python 3.12 and PowerShell from the repository root. The core analysis runs on CPU with Pillow. Install the application dependencies in a local environment.

```powershell
py -3.12 -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m unittest discover -s tests -p test_page_analysis.py
.venv/Scripts/python -m unittest discover -s tests -p test_enrollment_review.py
.venv/Scripts/python scripts/benchmark_enrollment.py
```

On this Windows machine, the generated 1240 × 1754 page yielded 18 detected lines for 18 intended lines. Analysis took **0.059 seconds** in a fresh process with **64.7 MiB peak process working set**. The timer includes decoding and alignment. The peak includes Python startup, fixture generation and loaded libraries. Run the command again to measure the current machine. [Benchmark](../scripts/benchmark_enrollment.py)

## Analysis contract

`analyze_page(image_bytes, transcript, *, recognizer=None)` accepts encoded single-frame PNG or JPEG bytes and a Python string. It validates a 20 MiB encoded limit, 20 megapixels, up to 100,000 transcript characters and up to 200 detected lines. The optional recognizer accepts one Pillow RGB crop and returns a string. Recognition failures add warnings and permit geometry-based alignment.

| Key | Value |
| --- | --- |
| version, revision | Integer schema version and current review version. Both start at 1. |
| width, height | Positive integers in original image pixels after EXIF orientation. |
| transcript | Exact input string, including line endings and whitespace. |
| lines | Ordered list of line records. An empty page can return an empty list. |
| warnings | List of page-level diagnostic strings. |
| next_review_id | Internal integer counter on reviewed pages for allocating stable IDs. Preserve it with the revision. |

| Line key | Value |
| --- | --- |
| id | Stable string within the analysis. Splitting creates two new IDs. Merging retains the first ID. |
| box | Four integers in left, top, right, bottom order. Right and bottom are exclusive. Boxes refer to the EXIF-oriented original even after internal downsampling or deskew. |
| word_boxes | Candidate word boxes in page coordinates before review. After confirmation these hold the approved boxes. |
| text, span | Exact substring and its start/end offsets. Offsets index Python Unicode characters. End is exclusive. Empty estimated spans can occur when there are more visual lines than words. |
| alternate_spans | Up to two suggested alternative start/end pairs when alignment provides alternatives. |
| recognized_text | Recognizer output, or an empty string when unavailable. |
| confidence, evidence | Heuristic score from 0 to 1 and a string describing the alignment evidence. Interpret confidence as a review cue. |
| warnings | Line diagnostics, including word count disagreement, potential clipping and uncertain recognition. |
| needs_review, confirmed, ignored | Boolean review state. Every new candidate starts pending. |
| words | Confirmed word regions as objects with word and box fields. Initially empty. |

## Corrections and export

`apply_corrections(analysis, expected_revision, operations)` validates and applies a batch to a copy, then increments the revision once. Operations run in listed order. A line selector accepts a current zero-based index or stable ID. Invalid operations raise ValueError. A stale revision raises RevisionConflict. When persisting a result, compare the stored revision in the same transaction as the update to prevent concurrent saves from overwriting each other.

| Operation | Required fields and effect |
| --- | --- |
| edit | Supply line and at least one of box, span, or text. Text-only edits must uniquely match the transcript. Use offsets for repeated phrases. A changed line requires fresh word confirmation. |
| add | Supply box and span or text. The new line is inserted in top-to-bottom order. |
| split | Supply line, boundary as a page-pixel y coordinate, and offset as a transcript character index. Alternatively provide two ordered parts with explicit boxes and spans or text. |
| merge | Supply the first line and an optional count, default 2. The consecutive rows become one covering box. Optional span and text override the inferred enclosing transcript span. |
| ignore | Supply line. The line stays in the analysis for inspection and contributes zero exported words. Editing it returns it to pending review. |
| delete | Supply line. The returned revision omits it. |
| confirm | Supply line and a words array. The labels must match all tokens of that line in order. Boxes must lie inside the line, be ordered left to right and have disjoint horizontal extents. |

`export_confirmed_words(image, analysis, expected_revision)` returns fresh JSON-ready regions in reading order. Pass an oriented Pillow image for a dimension check. A caller with an already-bound source page may pass None. The existing enrollment store uses each region to crop the original page. [Enrollment store](../handwriting_store.py)

### Worked example

The generated test fixture draws “Hello” and “Again” on a 360 × 140 page. For transcript `"Hello\nAgain"`, the run returned `line-0001` at `[15,18,79,38]` with span `[0,5]` and `line-0002` at `[13,89,84,113]` with span `[6,11]`. Both had confidence 0.55 from matching explicit line breaks. The first confirmation below exports a single word. The second line stays pending. [Runnable fixture and assertions](../tests/test_enrollment_review.py)

```python
from writing_hand_enrollment import analyze_page, apply_corrections, export_confirmed_words

page = analyze_page(image_bytes, "Hello\nAgain")
page = apply_corrections(page, 1, [{
    "op": "confirm",
    "line": "line-0001",
    "words": [{"word": "Hello", "box": [15, 18, 79, 38]}],
}])
assert page["revision"] == 2
assert export_confirmed_words(None, page, 2) == [
    {"word": "Hello", "box": [15, 18, 79, 38]}
]
```

## Manual acceptance with a consenting writer

Use one self-authored page and its exact typed transcript. Include two repeated words, punctuation, a short final line and a pair of letters with ascenders or descenders. Record the capture conditions. Keep samples and intermediate personal outputs in the local ignored data area.

1. Compare line placement, reading order, word boundaries and transcript spans against the source at full resolution. Count exact proposals before correction. Inspect clipping, skew, annotations, crossed-out text and touching lines.
2. Select a repeated phrase by span. Resize an incorrect box, split a joined line, merge fragmented lines and ignore a margin note. Verify that the page still reads in order and each changed line calls for confirmation.
3. Confirm a few lines. Export and inspect each crop at its source resolution. Verify exact token spelling, punctuation and distinct occurrences. Leave another line pending and verify that only confirmed words appear in the export.
4. Resubmit a prior revision and check that the newer review survives. Record the time for analysis and human correction, number of edits, accepted crop count, and whether any confirmed crop is mislabeled.
5. Repeat on a second capture of the same page if evaluating camera robustness. Mark the sample as passing only when a human verifies every exported region and the review can recover the intended words.

The automated benchmark exercises a clean, generated page. Real writer accuracy, difficult camera captures, cursive segmentation and correction time require measurement on consented pages. Multiple columns, substantial perspective distortion and heavily ruled or annotated backgrounds may require manual bounding boxes or a new capture.
