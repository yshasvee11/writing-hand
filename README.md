# writing-hand

**Few-Shot Joint Personalization of Linguistic and Handwriting Style with Character-Aware Reference Selection and OCR-Guided Verification**

## Overview

`writing-hand` is a two-stage personalized text and handwriting generation system:

1. **Linguistic Style Branch ([TinyStyler](https://arxiv.org/abs/2406.03874) + LLM Prompt Baseline)**: Learns a user's vocabulary, phrasing, punctuation, and sentence-structure tendencies from a small set of typed samples and rewrites arbitrary input text while preserving meaning.
2. **Handwriting Generation Branch (DiffBrush + Reference Selection + OCR Verification)**: Generates full handwritten text lines conditioned on the rewritten text and the user's enrolled handwriting samples, using **character-aware reference selection** and **OCR-guided candidate reranking** to maximize both visual writer fidelity and legibility.

## What It Can Do

- **User Enrollment**: Ingest paired typed + handwritten passages (for character/style alignment) plus additional independent typed passages (for vocabulary/syntax modeling).
- **Personalized Text Rewriting**: Convert any new text into the user's linguistic voice with controllable style-vs-meaning trade-off.
- **Character-Aware Reference Retrieval**: Automatically select the enrolled handwritten reference lines that best cover the characters and character sequences in the target text.
- **Handwritten Line & Page Synthesis**: Render realistic, style-consistent handwritten lines.
- **OCR-Guided Candidate Verification**: Generate multiple candidates per line, verify text accuracy with HTR/OCR, and rank outputs by style, content, readability, and layout consistency.
- **Controlled Benchmarking**: Evaluate language quality, handwriting style similarity (HWD/FID), and text accuracy (CER/WER) across 1, 3, 5, and 10 enrollment samples.

## Documentation

- [Detailed Project & Research Plan](docs/PLAN.md)

## Ethics & Responsible Use

This project is intended solely for personalized writing assistance and research with explicit writer consent. Generated outputs should be clearly labeled as synthetic; signature reproduction and document falsification are explicitly out of scope.
