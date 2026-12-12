# DiffBrush on Windows CPU

The upstream benchmark starts a distributed NCCL process group and selects a CUDA device before loading its model, including when invoked with the CPU flag. This Windows machine has an AMD Ryzen 5 150, Radeon integrated graphics, roughly 15.2 GiB of installed RAM visible to Windows, and zero CUDA devices. The local adapter runs the IAM inference network and DDIM sampler directly on one CPU. [Pinned upstream source](https://github.com/dailenson/DiffBrush/tree/da9addc1140bdfec463b2d41a974a0a392f80798)

## Install

From the project root with Python 3.12, install the optional worker in its own environment. The patch adjusts the allocation of training proxy parameters and avoids downloading ImageNet weights that the full DiffBrush state dictionary replaces.

```powershell
git clone https://github.com/dailenson/DiffBrush outputs/diffbrush-upstream
git -C outputs/diffbrush-upstream checkout da9addc1140bdfec463b2d41a974a0a392f80798
git -C outputs/diffbrush-upstream apply ../../scripts/diffbrush/cpu.patch
python -m venv outputs/diffbrush-venv
outputs/diffbrush-venv/Scripts/python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements/diffbrush-cpu.txt
```

Place the following assets under the indicated paths. The hashes record the copies tested locally. Use Get-FileHash to compare downloads. The glyph data comes from the pinned upstream checkout and is validated by the adapter.

| Relative path | SHA-256 | Source |
| --- | --- | --- |
| weights/diffbrush/DiffBrush-ckpt.pt | ed0d6059a3b0a68c18476c02ba2410d607fc478eaead597faa2483406c0082fa | [Official checkpoint](https://drive.google.com/file/d/1EWzBmLtnQ42cTf3k_CYQ-nF3RXCb35I6/view) |
| weights/diffbrush/vae/config.json | 786a7d21647ddea6a04b9675c03d3cb45e90a2f3c6da5fbda2c54ade040036de | [VAE config](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/tree/main/vae) |
| weights/diffbrush/vae/diffusion_pytorch_model.safetensors | a2b5134f4dbc140d9c11f11cba3233099e00af40f262f136c691fb7d38d2194c | [VAE weights](https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/tree/main/vae) |

## Render a line

```powershell
outputs/diffbrush-venv/Scripts/python scripts/diffbrush/render_line.py --reference outputs/diffbrush-upstream/test_data/168/c04-110-00.png --text "The quick brown fox returns home today." --output outputs/diffbrush-smoke/line.png --steps 15
```

Use a grayscale or color line crop on a light background as the reference. The adapter rescales it to a height of 64 pixels and uses a 1024-pixel canvas. Output is a grayscale PNG. The worker checks the IAM alphabet and enforces a maximum of 61 characters per line. For each line it samples one candidate and atomically writes the PNG. The studio sends one manifest per export so the worker loads the weights once. The original single-line command remains available. The default is 50 DDIM steps with seed 42. Review line text visually before use. This worker measures basic operational compatibility. Production throughput, character-level reliability on personal samples, and sustained multi-page workloads require separate qualification.

## Machine result

On 11 December 2026 the command above completed using the released checkpoint and CPU VAE. Its application timer reported 37.2 seconds from CLI dispatch through image save, excluding interpreter and top-level module startup. The 1024 × 64 PNG at `outputs/diffbrush-smoke/line.png` was opened for visual inspection and the requested sentence was legible. One upstream sample and one target line were used. The reference machine ran Python 3.12.10 and the pinned CPU packages in an environment with inherited system packages. Clean-environment reproduction and quality across new writers remain unmeasured.


## Passage export

The Windows launcher uses 15 DDIM steps. A passage may contain up to 4,000 supported characters and 96 wrapped rows. The studio preserves paragraph breaks, wraps lines to 61 characters, selects an enrolled word crop for each line using character overlap, and composes 22 rows per page. Single-page output supports PNG and PDF. Multi-page output uses PDF. The studio serializes neural exports and rewrites to fit the machine's memory.

The worker also accepts `--manifest PATH` in place of the single-line arguments. Supply a local JSON array with one object per nonempty line, containing `reference` (input image path), `text` (target line), and `output` (PNG destination). The seed advances by line position. The application builds each manifest in a temporary directory and releases its intermediate handwriting crops after export.
## Highest quality and fast preview

With neural workers installed, the studio selects **Personalized neural handwriting → Highest quality**. The first pass uses 50 DiffBrush DDIM steps. With TrOCR installed, the studio compares line candidates. It ranks text accuracy first and uses stroke thickness, lean and ink density as approximate visual tie-breakers. Newly reviewed multiline enrollments preserve genuine line crops. Older word-only profiles can supply a composite from complementary examples. A full-line crop provides evidence of spacing and connections that an isolated word lacks.

The initial render always completes. The 30-minute target controls how much additional sampling is attempted, based on elapsed time and estimated cost per remaining line. It is a soft target. More text or slower CPU inference can extend it. The final comparison for unresolved short lines can use a narrower output canvas. The export message lists any remaining OCR disagreements. Fast preview uses the existing 15-step path and one retry on a recognition mismatch.

An exact match to a confirmed source line reuses the writer’s original ink. In the local short-sentence comparison, 15- and 50-step fixed-width outputs both repeated words. A narrower 50-step candidate reduced repetition but dropped words. This is why the app keeps the best verified candidate and flags any remaining discrepancy. Eruku also ran locally and scored worse on that sentence. It remains an optional comparison.
