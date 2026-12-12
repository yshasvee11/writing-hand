# Writing Hand delivery plan

## Product and release scope

Writing Hand is a local Windows application for an individual who wants to turn new text into a page in their writing style. A writer enrolls with their own typed text and matching handwriting, reviews proposed wording, and exports the approved page. The first release targets English single-column samples. Quality is measured through successful enrollment, faithful wording, legible exports and acceptable waiting times on the supported hardware.

## Phase 1 — Hardware and product foundation

1. Inventory CPU, installed memory, graphics drivers, available disk and Python. Keep model caches on the workspace drive. Reproduce the inventory with `./scripts/check-machine.ps1 -Json`.
2. For TinyStyler, verify model access, install the pinned runtime in isolation, embed a real style example, generate text on the available device and retain a reproducible command. Record inference latency and memory where measurable. A successful import alone does not establish compatibility.
3. For DiffBrush, trace its official inference path, checkpoint and reference-image requirements. Test the actual device and record the earliest reproducible blocker. Qualify any adapted backend separately using custom content and references.
4. Provide an installation path and a local smoke test. The app must report backend availability and the method used to produce each result. Preserve the source wording whenever the user selects exact rendering.

## Phase 2 — Usable local workflow

| Workflow | Acceptance criteria |
| --- | --- |
| Enrollment | Save and reopen a writer profile, store the original transcript and sample locally, handle malformed uploads with actionable feedback, and support deleting the profile. |
| Language | Enroll self-authored excerpts, propose a rewrite, show the full text for review and allow editing before export. Keep exact wording available when the model is unavailable. |
| Handwriting | Accept approved text and a writer reference. Distinguish generated handwriting, reused handwriting samples and font-rendered text wherever available. Record unsupported characters or unavailable workers visibly. |
| Export | Complete a page from the selected profile, preserve all approved text, handle long lines and mark the output synthetic. Never silently truncate a document. |

## Phase 3 — Production qualification

- Bind the local service to loopback by default. Validate image size, dimensions and format before processing. Use server-generated artifact names, scoped access to profile files and local deletion. Keep essays, model caches and output images out of version control.
- Isolate ML workers from the web process. Bound inference time and input length, propagate errors and support cancel/retry. Record backend revision, elapsed time and failure reason without logging essays.
- Test startup from a clean environment, enrollment after restart, exact mode, missing weights, worker failure, repeated requests, profile deletion, corrupt images, and multi-page output. Include at least one genuine custom-content inference per supported neural backend.
- Before enabling commercial distribution, record redistribution permissions for every weight, tokenizer and font used in the build. Package only permitted artifacts.
- Run release acceptance on the target laptop with representative short and long passages. Record peak RAM, cold and warm timing, character accuracy and operator edits. Choose defaults from actual measurements. A full product release requires both personalized rewriting and arbitrary unseen text in the enrolled handwriting.

## Backend delivery decisions

CPU execution is the priority on this laptop. If local DiffBrush cannot generate asynchronously at acceptable quality and latency, qualify a compatible alternative or an explicitly configured private GPU worker. Keep writer images local unless the operator chooses and authorizes a remote backend. Treat missing checkpoints, GPU service access or redistribution rights as named deployment dependencies. Paper comparisons and publication milestones are outside the delivery schedule.
## Local release status

The local Windows studio implements enrollment, editable rewrite suggestions, handwriting export, and review of OCR discrepancies. The [acceptance report](ACCEPTANCE.md) records the measured end-to-end run and observed limitations. Use the [distribution inventory](DISTRIBUTION.md) when preparing a build for other users.
