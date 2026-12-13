# Writing Hand

Writing Hand is a local Windows app for turning approved text into a printable page using your own writing samples. Enroll with a self-authored essay, its handwritten copy and labeled word crops. Review the wording before exporting.

## Start the studio

Run the following in PowerShell from the checkout. Python 3.12 was used for verification.

```powershell
./scripts/start-studio.ps1
```

The launcher enables installed model workers. Use `-Lightweight` to start with the sample-based renderer and rule-based language suggestions. Open [Writing Hand on this laptop](http://127.0.0.1:8765). The application binds to loopback and stores writer profiles in the local data directory. Keep the terminal open while using the studio. Stop it with Ctrl+C.

## Use your own writing

1. Enter a profile name and paste your typed essay. Upload an upright PNG or JPEG of the handwritten version.
2. Choose Detect lines and align transcript. Review the proposals, correct uncertain boxes or spans, and confirm the lines to save. You can also select individual words manually. Include punctuation when it appears in the selected crop. Confirm enrollment.
3. Enter the new passage. Review any proposed rewrite before rendering. The sample-based renderer reuses enrolled words and displays other words in print. For unseen words in handwritten characters, use the letter-based renderer.
4. For more complete letter coverage, download the calibration sheet. Write one character inside its labeled box, below the label, leaving the heading, margins and grid intact. Use dark ink on a white background. Upload an upright, aligned scan or a digitally filled copy with the original proportions. Empty cells are permitted. The renderer identifies any missing characters needed for a passage.
5. Export a PNG or a multi-page PDF. The local glyph renderer preserves individual letter shapes. Personalized neural handwriting defaults to Highest quality. Its sampling budget targets roughly 30 minutes per export. The initial pass may take longer on long passages. Choose Fast preview for the previous 15-step behavior. Both support up to 96 wrapped lines. Check the exported page against your approved wording. The CPU trial reproduced a full sentence, and a separate trial repeated fragments on two short prompts.

## Model qualification

TinyStyler proposes wording from an essay and DiffBrush aims to synthesize complete handwritten lines from references. Each has a separate runtime qualification report. The CPU renderers run independently of model downloads.

- [TinyStyler setup and machine result](docs/TINYSTYLER.md)
- [DiffBrush compatibility and quality settings](docs/DIFFBRUSH.md)
- [Optional Eruku handwriting worker](docs/ERUKU.md)
- [Product delivery plan and release criteria](docs/PLAN.md)

## Studio design and frontend build

The studio uses a light ivory and pearl palette. Its primary actions use the original WebGL glass layer, and its export format selector uses the Liquid Glass segmented control. The browser loads a checked-in local bundle. For changes to the React components, run `npm ci` and `npm run build` from `frontend/`. Native controls remain available with reduced motion. The license is included under `frontend/vendor/liquid-glass/`. [Liquid Glass source](https://github.com/bilalgursen/liquid-glass) · [Component documentation](https://liquidglass.onemorethink.dev/docs)

## Verification

```powershell
./scripts/check-machine.ps1 -Json
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Use synthetic or explicitly consented samples. Local profile data, generated documents and downloaded weights are excluded from Git.

## Repository layout

| Location | Contents |
| --- | --- |
| `app.py` | Flask routes and local service entry point |
| `writing_hand/` | Profile storage, language review, page rendering and verification |
| `writing_hand_enrollment/` | Automatic page analysis, reviewer edits and confirmed word boxes |
| `frontend/`, `templates/`, `static/` | Editable glass controls, Flask page and browser-ready assets |
| `scripts/`, `requirements/` | Local launcher, optional model setup, inference workers and pinned ML dependencies |
| `tests/` | Product workflows, enrollment, rendering and error handling |
| `docs/` | Setup, release criteria, qualification records and [paper index](docs/papers/README.md) |
| `weights/`, `data/`, `outputs/` | Local model weights, private profiles and generated artifacts |

See the [enrollment guide](docs/ENROLLMENT.md) for analysis and correction contracts and the [OCR guide](docs/OCR.md) for offline line verification.

## Local release record

The [acceptance report](docs/ACCEPTANCE.md) gives the measured CPU timings, memory use and quality findings. Long DiffBrush exports can be cancelled from the studio and retried using Export page. [Distribution inventory](docs/DISTRIBUTION.md)

### Export to Google Colab

Choose a writer, review the passage, then select **Colab GPU** under **File type** and export. The downloaded notebook contains the approved text and the handwriting crops needed for that passage. Open [Google Colab](https://colab.research.google.com/), select **File → Upload notebook**, choose a GPU under **Runtime → Change runtime type**, and run all cells. The first run fetches model weights. GPU availability and download time depend on the session.

The notebook uses DiffBrush with OCR-ranked candidates and a soft 30-minute rendering target. Its final cell downloads a ZIP containing a multipage PDF, a PNG for each page, and a JSON list of lines flagged for review. Rerun the final cell to download again while the runtime is connected.
