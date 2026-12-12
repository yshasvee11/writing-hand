# Distribution inventory

The Git checkout contains application code, browser assets and source links. Python environments, model weights, the nine supplied research PDFs, writer profiles and generated handwriting are local artifacts. The demo handwriting image on the development laptop uses an IAM reference crop. The UI detects its presence and supports a clean installation without it.

| Component | Evidence and distribution decision |
| --- | --- |
| Liquid Glass | The vendored component source includes its MIT notice. [Upstream license](https://github.com/bilalgursen/liquid-glass/blob/main/LICENSE) |
| Browser bundle | React, React DOM and Scheduler include MIT notices. UI SDK packages include Apache 2.0 terms. Copies accompany the bundle. [Notices](../static/frontend-licenses.txt) |
| TinyStyler | The generator model card declares MIT and the T5 base declares Apache 2.0. The separate style encoder card does not declare a license in its model metadata. The installer downloads these components independently. [Generator](https://huggingface.co/tinystyler/tinystyler) · [T5](https://huggingface.co/google/t5-v1_1-large) · [Style encoder](https://huggingface.co/AnnaWegmann/Style-Embedding) |
| DiffBrush | The inference code repository includes an MIT license. The IAM checkpoint comes from a separate download. A commercial checkpoint redistribution grant has not been verified. The VAE source identifies CreativeML Open RAIL-M. [DiffBrush](https://github.com/dailenson/DiffBrush) · [VAE source](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5) |
| TrOCR | The model card documents IAM fine-tuning. Its model metadata does not declare a license. The worker downloads a pinned revision for local use. [TrOCR weights and card](https://huggingface.co/microsoft/trocr-small-handwritten) |
| Handwriting references | Public access to a paper or dataset and permission to distribute its contents are distinct. The shared checkout provides a paper index and primary links. Confirm the applicable terms for any sample, model or dataset included in a commercial build. [IAM database](https://fki.tic.heia-fr.ch/databases/iam-handwriting-database) · [Paper index](papers/README.md) |

The tested deliverable is the local, single-writer Windows studio. Commercial packaging of model artifacts and release claims about accuracy across real writers require separate evidence.
