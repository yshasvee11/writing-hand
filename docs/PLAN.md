# Project Plan: `writing-hand`

See the full architecture, model comparison, research novelty, and evaluation protocol below.

## 1. Core Architecture & Model Selection

`writing-hand` separates **linguistic personalization** and **visual handwriting synthesis** into two diagnosable stages:

1. **Language Style Branch**
   - **Primary**: **TinyStyler** (Findings of EMNLP 2024) — 800M-parameter LM conditioned on pre-trained authorship embeddings with style-strength interpolation.
   - **Baseline**: **Augmented Zero-Shot LLM** prompting (Reif et al., 2022).
2. **Handwriting Generation Branch**
   - **Primary**: **DiffBrush** (ICCV 2025) — full text-line diffusion with content-decoupled style learning, public code, and pretrained weights.
   - **References & Baselines**: **InkSpire** (ICLR 2026, quality ceiling reference), **DiffusionPen** (2024), **VATr** (CVPR 2023, rare-character visual archetypes), and **Eruku** (WACV 2026, autoregressive baseline).

## 2. Research Novelty

1. **Character-Aware Reference Selection**: Index enrolled handwritten lines with transcripts and style features; retrieve the best reference lines per target line using both global style similarity and character/n-gram coverage.
2. **OCR-Guided Candidate Verification**: Generate $K$ candidates per line, run HTR/OCR, and rerank using:
   $$S = \alpha S_{\text{style}} + \beta S_{\text{content}} + \gamma S_{\text{readability}} - \delta E_{\text{layout}}$$
3. **Low-Resource Personalization Protocol**: Controlled evaluation under 1, 3, 5, and 10 enrollment samples.

## 3. Planned Repository Layout

```text
writing-hand/
├── README.md
├── docs/
│   └── PLAN.md
├── configs/
├── src/
│   ├── enrollment/
│   ├── text_style/
│   ├── reference_selector/
│   ├── handwriting/
│   ├── verification/
│   ├── evaluation/
│   └── api/
├── web/
├── scripts/
└── tests/
```

## 4. Phased Roadmap

1. **Phase 1 — Environment & Baselines**: Verify DiffBrush and TinyStyler inference + Augmented Zero-Shot LLM baseline.
2. **Phase 2 — Evaluation Harness**: Implement CER/WER, HWD, FID/KID, writer-classifier accuracy, meaning preservation, and style-similarity metrics.
3. **Phase 3 — Novelty Modules**: Implement character-aware reference selection and OCR-guided candidate verification/reranking.
4. **Phase 4 — Ablations & Studio UI**: Run controlled ablation matrix across 1/3/5/10-shot regimes and build CLI/FastAPI + Web UI.
