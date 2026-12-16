# Writing Hand | Natural paragraphs and personal pages

Research and delivery plan · 14 December 2026 · Windows studio and optional Colab T4

**First release goal** — Give a writer a printable page of new, approved prose that resembles the way they fill a sheet of paper. They should recognize the margins, line rhythm, paragraph starts, size of the letters and ink. They should be able to correct one line without losing the rest of the page.

This is a design proposal. No generator, profile migration, training run or new benchmark result is implied. The first release assumes single-column English prose, existing PNG and PDF exports, local processing by default and explicit opt-in for Colab.

**Reading guide** — Start with the [paired preview](#1-the-first-comparison-to-build) and [implementation order](#7-implementation-order-and-boundaries). See [sample collection](#5-sample-collection-for-your-own-handwriting) before preparing personal pages. The [current project](#2-what-we-already-have), [page design](#3-how-to-build-the-personal-page), [research decisions](#4-which-research-should-change-the-design) and [evaluation protocol](#6-how-to-decide-whether-it-actually-improved) explain the supporting decisions.

## 1. The first comparison to build

Take one genuine page for layout measurements and one different passage for generation. Generate the passage once. Make two previews from exactly the same chosen line images, line breaks and order. Let the writer switch between them and examine the reference page alongside.

| Feature | Existing grid | Personal page |
|---|---|---|
| Line placement | Top edges of image rectangles align to fixed rows | The writing rests on baselines estimated from the ink |
| Paragraphs | Newlines consume rows | Paragraph starts use measured indentation or extra space according to the sample |
| Continuity | Every row starts at the same coordinate | The body margin and spacing follow the writer's observed range across neighboring lines |
| Short final line | Same rectangular image slot as body lines | Ends where the last stroke ends, without stretching to fill the width |
| Page end | A break after 22 rows | A break when the next line and its descenders no longer fit above the footer |
| Corrections | An export can require another generation job | Replace one flagged line and recompose only the affected area |

**Example.** Suppose a writer starts body lines 19 mm from the left edge, indents a new paragraph by 6 mm and normally writes at an 8 mm baseline interval. On the next paragraph, the first line starts near 25 mm and the continuation returns near 19 mm. If the paragraph continues on page two, the first line there stays a continuation. A short ending remains short. These numbers illustrate the behavior and are not settings for every writer.

Keep the line images fixed during this first comparison. If the personal page wins, we can attribute that gain to composition. Then test width prediction and different line breaks separately. Never pick a wrapping length because it gave a lower error rate on CVL.

## 2. What we already have

| Evidence in this checkout | Consequence for the design |
|---|---|
| [Page analysis](../writing_hand_enrollment/analysis.py) returns dimensions, line and word boxes, text spans, confidence and warnings. [Review](../writing_hand_enrollment/review.py) supports corrections. | Reuse the corrected geometry. Make paragraph grouping and the page boundary reviewable. |
| [Enrollment](../writing_hand/enrollment_routes.py) saves into a new profile. [Storage](../writing_hand/handwriting_store.py) consumes the draft, stores cropped grayscale reference lines and keeps one sample per profile and token. | Capture measurements before discarding the draft. Crops alone cannot recover page margins, paragraph gaps or original pen color. Preserve repeated word occurrences separately. |
| [Reference selection](../writing_hand/references.py) already considers character and within-word letter-pair coverage, then length. | Add quality and paragraph consistency to the current method. Preserve its benefit for uncommon text. |
| [Local neural export](../app.py) and [Colab passage export](../scripts/colab/generate.py) both place images on 1240 × 1754 pages with an 80-pixel start, 70-pixel row pitch and 22 rows. [Glyph rendering](../writing_hand/glyph_renderer.py) has its own placement rules. | First share placement between the two neural export paths. Bring glyphs and enrolled words into that same system after parity tests. |
| [Verification](../writing_hand/verification.py) already retries, compares character and word edits, then scores ink features. [The CVL worker](../scripts/cvl/worker.py) uses the same candidate policy with a different execution budget. | Keep this as the line baseline. Measure text and appearance again after page composition. |
| [Local jobs](../writing_hand/export_jobs.py) keep recent results in memory. [The evaluation notebook](../scripts/cvl/session.py) checkpoints cases to Drive. | Recovery in the evaluation notebook does not automatically cover ordinary document exports. Add document recovery separately. |

### What the existing numbers mean

The [saved T4 report](../outputs/collab-output/Writing%20Hand%20CVL%20-%2091a6dbf15c4c-20261213T144712Z-1-001/Writing%20Hand%20CVL%20-%2091a6dbf15c4c/summary.json) covers 311 lines from 281 writers. Selected outputs had 5.954% character error, 14.543% word error, 130 exact OCR matches and 181 disagreements. Mean render time was 8.749 seconds per line. These figures precede the latest retry changes.

TrOCR helped choose the winners. It matched only 9.968% of the real CVL lines exactly against the extracted labels. Human handwriting, imperfect labels, punctuation conventions and OCR errors can all contribute. **The 181 disagreements are a review queue.** They are not 181 proven generation failures. No page-level accuracy or identity percentage follows from this experiment.

There is a second comparison issue. The [DiffBrush paper, section 4](https://openaccess.thecvf.com/content/ICCV2025/papers/Dai_Beyond_Isolated_Words_ICCV_2025_paper.pdf) describes a CVL experiment with 283 training writers and 27 test writers. This checkout's [builder](../scripts/cvl/build.py) uses the directory named testset with 283 writer folders and an IAM-configured worker. Record writer IDs, checkpoint provenance and split files. Do not infer exposure or independence from directory names, or compare our selected-line CER with the paper's downstream recognition results.

## 3. How to build the personal page

### A. Capture the page while it still exists

1. Add **Add page to existing writer**. Keep a stable writer ID, a separate ID per page and a version for each published profile. A new page must not overwrite a previous line numbered 1. Retain the existing profile if an import fails.
2. During review, show sheet edges, body region, baselines and paragraph starts over the scan. Let the writer classify a line as body, heading, paragraph start, list item or ignored. Exclude printed instructions and unrelated marks. Allow a correction when a short line is a heading rather than a paragraph ending.
3. Save reviewed geometry, source dimensions, orientation and confidence before draft deletion. Measure ink color from the color scan before grayscale conversion. Store derived statistics locally. Make keeping the full scans a separate choice. Deleting a page should remove its derived examples and refresh the profile.
4. Keep legacy profiles usable. Where only cropped images remain, use the current grid or user-specified margins. Let the user add one full sheet to unlock personal layout. Do not invent a measured page profile for an old account.

### B. Estimate what belongs to the writer

| Measurement | How to estimate it | What can go wrong |
|---|---|---|
| Body margin and paragraph indent | Use the median start of ordinary lines, then compare confirmed first lines against it. Normalize by sheet width. | A cropped photo hides the true margin. Ask for a page outline or use a manual setting. |
| Usable width and right edge | Estimate the envelope of full body lines. Exclude short final lines, headings and deliberate breaks. | A short sentence does not imply a large right margin. |
| Baseline and writing size | Estimate where the main bodies of letters sit across each line. Track main letter height separately from tall strokes, dots and descenders. | Aligning the lowest pixel makes words containing g, p or y jump upward. |
| Line and paragraph spacing | Measure distances between baselines over their shared horizontal extent. Separate paragraph transitions, explicit blank lines and within-paragraph gaps. | Blank rows, ruled lines and section headings can inflate spacing. |
| Word spacing and average width | Use confirmed word boxes, measured ink width, spaces and letter composition to predict line fit. | Connected cursive and inaccurate word boxes make isolated gaps unreliable. Fall back to full-line widths. |
| Color and darkness | Estimate foreground ink relative to the local paper color. Group consistent pen and paper combinations. | Shadows, compression and page rules can become false pen traits. Never infer actual pen pressure from a scan. |

Use sheet-relative coordinates for placement and local letter height for handwriting proportions. Use physical units only when paper dimensions are known. Correct camera perspective from the sheet boundary. Preserve genuine writing slope. [Grüning et al.](https://arxiv.org/abs/1802.03345) separate baseline detection from grouping pixels into individual lines, a useful extension if the current projections fail on curved or touching lines.

Start with medians and robust ranges. A single page can support a useful estimate of ordinary line spacing while providing little evidence about paragraph starts. Mark each feature as measured, manually set or defaulted. With several pages, learn separate settings for ruled paper, plain paper and different deliberate writing styles. Avoid mixing them automatically.

### C. Keep a paragraph coherent

Choose a representative set of clean, genuine reference lines for the passage. Prefer one consistent pen and writing mode. Choose a nearby reference when it covers a difficult letter combination better. Reject clipped, blurry and mislabeled references. Compare this with the existing per-line selector on identical text.

Use the writer's typical geometry as a starting point for each paragraph. Let nearby lines vary together within the observed range. Return gradually toward the typical baseline interval and left edge rather than accumulating random movement. Start a new paragraph with the writer's usual transition. A ruled page should follow its actual ruling. On a plain page, allow gentle drift only where evidence supports it.

The line generator already introduces slant, word spacing and local irregularity. Measure the generated line first and correct only the difference that matters for the page. Avoid independent random rotation, artificial shake and per-letter distortion. [My Text in Your Handwriting](https://researchportal.bath.ac.uk/files/157632649/my_text_in_your_handwriting.pdf) treats horizontal spacing, vertical drift, joins and texture as related properties. Our raster line approach can influence placement much more reliably than the connections inside a word.

### D. Protect approved wording and line breaks

- Preserve an immutable copy of the approved text and its paragraph boundaries. Keep an ordered mapping from each rendered line to the exact source span. Distinguish a user-entered break from a model chunk or an automatic page break. Never rewrite text to make it fit.
- **First preview:** preserve existing breaks and generated lines. **Optional natural flow later:** predict the width of whole words in the chosen writer's hand. Fit them to actual available space after indentation. Keep dates, times, measurements and identifiers together where possible.
- The current adapter's 61-character limit, 4,000-character passage cap and 96-row job cap remain visible constraints. A model request and a visible line are separate concepts. Initially use the existing safe breaks. A future multi-segment line should join only at a verified word gap and pass a seam and content check. Warn on unsupported text or an oversized token. Never silently truncate it.
- After rendering, measure actual ink bounds. If a line overflows, first use available whitespace, then try another acceptable candidate. With automatic flow enabled, replan only the affected paragraph. With fixed breaks, show the overflow and offer a wider page or explicit adjustment. Never stretch a short ending to the right margin.

### E. Place and validate the ink

1. Keep a grayscale ink mask and its baseline for each line. Remove the rectangular white background while retaining light strokes, dots and punctuation. Align baselines with a shared scale for the paragraph. Apply ink color once per pen style.
2. Establish safe margins and a reserved footer area. Test the actual top and bottom stroke contours of neighboring lines, including punctuation, before committing placement. Increase the gap locally or move the line to the next page when ink would collide. Keep headings with their first body line and avoid a lone paragraph line at a page boundary where feasible.
3. Render paper, optional ruling, handwriting and the existing synthetic-output label as separate layers. Use one page plan for preview, PNG and PDF. Higher export resolution alone cannot recover detail missing from a 64-pixel source line.
4. Check clipped ink, missing components, overlaps, reading order, duplicated spans and forgotten pages. Compare recognition before and after composition. A newly introduced disagreement triggers review of the composition, before spending GPU time regenerating the text.

### F. Make the page editable and recoverable

Offer **Original grid**, **Personal page** and **Compare**. Display where measurements came from. Let the writer adjust margins, indentation, spacing, ink and paper. Changing the paper or a margin should reuse cached line images whenever the text and fit stay valid.

On a flagged line, show the approved text, rendered crop, recognition differences and alternate candidates. Provide actions to keep, regenerate or replace that line, and lock accepted lines. A targeted retry should preserve unrelated ink. If a change shifts a page break, preview the affected pages first.

Save each completed line, its text span, reference identity, model revision, seed, checksum and review status. Store the page plan separately. Use stable line IDs instead of batch position for reproducible regeneration. A styling change invalidates composition only. A changed prompt invalidates the affected image. On reconnect, verify the saved inputs and outputs before reuse. Local jobs should stay local. Colab should receive only the selected crops, approved content and necessary layout measurements after the user chooses it.

## 4. Which research should change the design?

### Two paragraph approaches worth testing

**First runnable comparison — Mayr et al., Zero-Shot Paragraph-level Handwriting Imitation.** This work generates a paragraph jointly from reference handwriting and target text. The [IJCV paper, especially sections 4–5](https://link.springer.com/article/10.1007/s11263-025-02525-0) discusses duplicate and swapped characters, unusual paragraph shapes and sensitivity to unfamiliar inputs. The authors provide [checkpoint instructions](https://github.com/M4rt1nM4yr/paragraph_handwriting_imitation_ldm) and a [demo with explicit line breaks and a 768 × 768 style input](https://github.com/M4rt1nM4yr/paragraph_handwriting_imitation_ldm/blob/main/demo.py). Test short multi-line paragraphs on the T4 after checking the release and usage terms. Compare all words, including the ends of lines and the last line. Record GPU memory, runtime and cost of correcting a single error. Published A40 timing does not predict T4 performance.

**Best design reference — InkSpire, ICLR 2026.** The [paper, sections 3.1–3.3 and 4.2–4.3](https://openreview.net/pdf/454e7f44f3ab45a5d4d61234bf9be5435424edac.pdf) separates the prediction of positions from the generation of handwriting. It models relative geometry and uses masked multi-line generation, including local edits. Borrow the separation now. In English, start with reviewed line and word boxes. Evaluate multi-line generation and editing only after confirming a usable release and hardware fit. I did not verify a ready-to-run public InkSpire checkpoint. Its line-level benchmarks alone do not establish page fidelity on our data.

Both approaches should output a paragraph block with a source span and an ink boundary. The common page system still owns paper, margins, pagination, footer and export. A new backend must be able to fail on a single block without losing the document.

### Decisions on the other proposed models

| Priority | Candidate and evidence | Experiment and decision |
|---|---|---|
| Keep | [DiffBrush](https://openaccess.thecvf.com/content/ICCV2025/papers/Dai_Beyond_Isolated_Words_ICCV_2025_paper.pdf) | Keep the operational full-line generator. Its analysis describes tradeoffs between easier recognition and style. Preserve both measures in every experiment. |
| First independent evaluator | [HTR-VT](https://arxiv.org/html/2409.08573v1) uses a different recognition architecture with CTC. | Check its alphabet, preprocessing and real-line accuracy first. Freeze it for offline evaluation. It must never select the candidate it scores. |
| First repair experiment | [DTLR](https://proceedings.neurips.cc/paper_files/paper/2024/file/4acb23d5d9b4bea566799afac0ee3125-Paper-Conference.pdf) recognizes and locates characters. | Show probable errors beside the original prompt. Test location quality on manually marked examples before attempting any patch. Connected cursive stays a line-level retry. |
| First learned style experiment | [DiffusionPen](https://arxiv.org/html/2409.06065v1) learns word-level style representations with classification and metric learning. [Released assets](https://huggingface.co/konnik/DiffusionPen) include style models. | Test several genuine words per writer. Compare same-writer and unrelated-writer retrieval using different text and pages. Avoid shrinking an entire line into a word-shaped input. Only use embeddings in ranking if the comparison works. |
| Variable-width line comparison | [Emuru](https://openaccess.thecvf.com/content/CVPR2025/papers/Pippi_Zero-Shot_Styled_Text_Image_Generation_but_Make_It_Autoregressive_CVPR_2025_paper.pdf) and [Eruku](https://arxiv.org/html/2510.23240v1) address autoregressive text images. | The [local Eruku test](ERUKU.md) failed on one sentence. Check image normalization, exact style transcript, output stopping and guidance against the [released example](https://huggingface.co/blowing-up-groundhogs/eruku). Benchmark both on names, headings, dates and long sentences before enabling either. |
| Later research | [Writer and character style separation](https://arxiv.org/html/2303.14736v2) and [CA-DIFF](https://link.springer.com/article/10.1007/s10032-026-00623-4) | Compare repeated letters, joins and rare characters. These methods offer research ideas. The existing DiffBrush worker has no plug-in interface for their learned features. |
| Separate input mode | [DiffInk](https://arxiv.org/html/2509.23624v1) uses pen trajectories as its reference. [HandwritingAgent](https://arxiv.org/html/2606.18788v2) explores generated SVG strokes. | Pilot digital-pen enrollment if editable strokes become a priority. Scans do not directly record stroke order. Validate content, cost and privacy before adopting a model-driven SVG route. |

### Text verification and repair

1. Keep approved wording separate from optional language rewriting. Check unsupported characters before starting an expensive job. Preserve both the literal transcription and any normalized diagnostic comparison.
2. Give numbers, decimal points, times, units, negations and identifiers explicit review status. A missing colon in 9:30 can change the meaning. A high style score must never clear that warning. When recognizers disagree, mark uncertainty. When none of the candidates is satisfactory, show the best attempt and the unresolved issue.
3. Rank visually viable candidates by text fidelity first. Among equivalent readings, prefer agreement with the writer's reference set and with neighboring lines. Reject obvious blanks and clipping. Keep the current selector as the comparison case and log why any winner changed.
4. Start by regenerating only the affected line. Try word repair only when a clean gap exists on both sides. Recheck the entire line after repair. Never splice through a cursive join. A confirmed personal glyph is an optional fallback for isolated digits or symbols. Label its use and check the result.
5. Save preferences separately from genuine handwriting. A user's choice between two synthetic images can inform ranking. It must not silently enter the genuine enrollment set or future training labels.

## 5. Sample collection for your own handwriting

**One uncropped sheet is enough for the first preview.** For a serious personal pilot, use five sheets as a starting experiment. Keep the last two out of enrollment. This is a proposed study design, not a model minimum.

| Sheet | What to write | Use |
|---|---|---|
| 1 | Ordinary notes in your usual hand with two or three paragraphs and natural endings | Body margin, line spacing, pen and size |
| 2 | A heading, several short paragraphs, a list and a continuation | Distinguish block types and indentation |
| 3 | Normal prose containing names, times, dates, measurements and repeated words | Character coverage and variability |
| 4 | A new passage written on another day on the same type of paper | Held-out comparison against your real handwriting |
| 5 | Longer notes with a page transition or a different writing context | Held-out test of consistency and difficult content |

Keep the whole sheet visible, including blank edges. Use even light and an upright color scan or a near-perpendicular photo. Record the paper size and whether it is ruled. Write normally, with no forced line length. Preserve actual spelling, punctuation, line breaks and empty lines in the transcript. Mark headings and paragraph starts separately. If switching pens or using a distinctly faster hand, label that change. Exclude signatures and unrelated personal information.

The current CVL test folder contains **1,415 page files and 1,415 XML files**. Check page-to-annotation matching before using them. Use full-page coordinates for line detection and spacing tests, excluding printed material. The embedded evaluation crops have lost absolute position and color. CVL's copied passages and form boundaries are weak evidence for how a person freely organizes their notes. Keep personal pages separate and respect the [dataset terms](../dataset/cvl-database-1-1/cvl-database-1-1/readme.txt).

## 6. How to decide whether it actually improved

### Run the comparisons in this order

| Run | Change under test | Hold constant |
|---|---|---|
| A | Current fixed grid | Save generated lines, chosen references, seeds, text and order |
| B | Personal placement and ink | Reuse every A line unchanged as input. No new generation cost |
| C | Optional width-aware paragraph flow | Same approved passage, profile, backend and retry allowance. Compare complete passages because line counts can change |
| D | Quality-aware reference selection and paragraph consistency | Fix the approved line plan. Add one selection feature at a time |
| E | Targeted verification and repair | Same prompts, absolute time budget and independent evaluator |
| F | Whole-paragraph model vs the best line-based system | Same writer pages, unseen text, requested layout and hardware. Allow equivalent corrections and time them |

Use the 311 saved results for paired line checks where case IDs match. They cannot be stitched into multi-line examples from a consistent writer and passage. Use fresh consecutive paragraphs for page testing. Disable exact-source reuse in generative comparisons and report real reuse and printed fallbacks separately in product tests.

**Pilot size.** Begin with one writer and two unseen passages to debug. For a broader pilot, try 10 consenting writers with three reference pages and two held-out passages each. Include a common passage across writers to control for content and an individual unseen passage. Hold some writers out of every tuning decision. Keep one real multi-page test, one ruled-paper test and one difficult numbers-and-punctuation test per supported mode. Increase the sample before claiming generalization.

**T4 planning.** Twenty 10-line paragraphs would require about 29 minutes of generation at the old 8.749 seconds per line. That is arithmetic for one configuration, excluding startup, upload, verification overhead and retries beyond the old policy. Reuse the same 200 lines for A and B. Schedule additional generator comparisons in separate resumable sessions. Time the current implementation again before committing to a case count.

### Acceptance checklist

| Question | Evidence required before enabling personal layout by default |
|---|---|
| Did layout lose content? | Every approved source span accounted for once and in order. No clipped or missing ink, unintended overlaps, hidden footer collisions or silent fallbacks in the release suite. Confirm challenging dots, punctuation and descenders visually. |
| Does it resemble the writer's page? | Compare margin, indentation, baseline slope, spacing, body height and right-edge variation against the writer's held-out pages. Report how much the same writer naturally varies between genuine pages. |
| Is it convincing to people? | Blind A/B comparison with randomized sides and a separate real reference. Ask about page resemblance, legibility and preference separately. Allow ties. Report per-writer results, confidence intervals grouped by writer and failures. Expand the trial if the result is inconclusive. |
| Is the wording right? | Independent character and word error, exact paragraphs, digit and punctuation errors, repeated or missing words, plus human transcription of a preselected sample. Compare selected crops to final page crops to isolate damage from placement. |
| Does the writing stay consistent? | Report [Handwriting Distance](https://papers.bmvc2023.org/0007.pdf) over matched collections, independent writer retrieval and style drift across lines. Keep ink thickness, slant and density for debugging. No single score is an identity percentage. |
| Can a user finish a document? | Measure cold start, warm generation, composition, peak GPU memory, time per accepted page, manual corrections and recovery after interruption. Reopening a completed job should not regenerate accepted ink. |

**Decision rule.** Ship the new mode as opt-in first. Make it the default only after passing all content and geometry checks, improving blind page preference with credible evidence across writers, and finding no meaningful loss of readability. If one writer or paper type regresses, retain a clear fallback and investigate. Set text and latency tolerances before comparing model variants. Do not treat the percentage goals in the pasted roadmaps as measured forecasts.

## 7. Implementation order and boundaries

| Order | Deliverable | Exit condition |
|---|---|---|
| 1 | Save reviewed page geometry, add pages to a writer, retain old profiles and create a fixed-grid reference export | A profile can be reopened, edited and deleted without losing other samples. Uncertain measurements are visible |
| 2 | Shared page composer, personal baseline placement, indentation, ink mask, safe pagination and paired preview | Same line images can be compared locally and in Colab. Changing paper needs no inference. The release suite catches collisions and clipped marks |
| 3 | Editable review, locked lines, export recovery and optional natural flow | A line can be corrected and a multi-page job resumed without changing unrelated ink |
| 4 | Independent recognition, held-out page evaluation and writer retrieval | New scores are separated from the selector. Human review explains the largest disagreements |
| 5 | Reference quality, paragraph-aware selection, adaptive retries and persistent inference workers | Improvements survive matched tests on unseen prompts. Benchmark caching and batching before changing numerical precision |
| 6 | Paragraph model pilot and variable-width generator comparison | Keep alternatives only where they improve the measured quality, reliability or cost of a specific task |

Prepare the held-out data and evaluation protocol during step 1. Complete independent evaluation before promoting any new default. Add the common composer alongside the current grid, leaving profile deletion, consent, local export and the original notebook available throughout. No wholesale directory rewrite is needed.

### Later work that should not delay natural pages

- **Speed.** The CVL worker already keeps models loaded. Production quality export launches workers across passes. Measure that overhead first. Try persistent workers, cached reference preprocessing and batching similar widths. Benchmark reduced precision against punctuation, faint strokes and rare characters. Retain the current precision if fidelity falls.
- **Personal adaptation.** Start with multiple real examples. Consider small adapters only if retrieval and layout still miss the writer's letter forms. Compare with a frozen model on unseen sentences and another writing session. Require a real style gain without worse text fidelity or memorized passage reuse.
- **Equations, code and diagrams.** Represent mathematical structure, indentation, table cells, graph edges and label positions explicitly. Render handwriting within those constraints and verify symbols separately. [DiffMath](https://arxiv.org/html/2606.19939v1) provides a research direction for mathematical relations. Do not ask a prose generator to invent the structure.
- **Hindi and other scripts.** Treat Devanagari as a separate recognition, segmentation and generation track. Test grapheme clusters, matras and conjuncts. [DohaScript](https://huggingface.co/datasets/SIR-Lab/DohaScript) offers a starting point for page analysis. A single page per writer cannot independently support multi-page personalization testing.
- **Brain and LectureScribe.** Preserve headings, lists and paragraphs when passing approved notes into the studio. Keep profile images and derived writer features local. Pass an opaque profile reference, never a raw profile in general agent memory. Retain synthetic provenance in exports.

**First demonstration to request:** one real reference sheet, one new two-paragraph passage, two synchronized previews and a marked-up view of the detected baselines. The writer can adjust spacing, inspect a flagged time or number, correct one line and export a readable PDF. That demonstration resolves the central question before investing in another large model.
