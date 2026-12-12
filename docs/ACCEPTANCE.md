# Local release acceptance

## Windows CPU run

On 12 December 2026 the studio was tested on the target Vivobook with its AMD Ryzen 5 CPU and integrated Radeon graphics. The end-to-end check used a temporary SQLite database, the local handwriting fixture, the installed model weights and the normal Flask routes. The reviewer confirmed seven word crops and supplied two approved lines for the export. Model processes were started on demand. The times include loading each worker.

| Operation | Observed result |
| --- | --- |
| TrOCR-assisted enrollment | 10.6 s. One line detected, seven word boxes confirmed and profile saved. |
| TinyStyler rewrite | 17.0 s for two sentences. The suggestion retained the second sentence and omitted the first. The UI presents editable wording. A regression check covers a warning for a source sentence with no substantive word overlap in the proposal. |
| DiffBrush generation, OCR, retry and PDF composition | 121.8 s for two lines at 15 DDIM steps. PDF export returned 50,934 bytes. Both lines still differed from their approved text according to the recognizer and were marked for human review. |
| Process memory | Peak sampled aggregate working set of 3,411 MiB for the test process and its descendants, sampled approximately four times per second. Shared pages can be counted more than once. |
| Deletion | The test profile was removed successfully. |

## Release checks

- The clean application environment passed 25 automated tests covering page analysis, transcript alignment, revisions, failed OCR recovery, enrollment persistence, writing-style warnings, rendering, candidate selection, cancellation and retry.
- Chrome exercised a live Waitress instance on loopback. The test enrolled a sample using detection and review, downloaded a PDF, cancelled a background neural export, and deleted the test profile. No page exceptions or horizontal overflow occurred at 390 pixels.
- The profile and glyph renderers provide an exact-wording workflow. Generated handwriting can repeat or omit characters. OCR agreement is a recognition result and requires visual review where accuracy matters.
- The [enrollment guide](ENROLLMENT.md) includes a manual acceptance protocol for consenting writers. Performance and fidelity across a representative cohort are unmeasured. The [distribution inventory](DISTRIBUTION.md) records the separate status of code, model weights and datasets.
