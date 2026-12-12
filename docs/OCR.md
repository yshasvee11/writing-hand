# Offline handwriting recognition

The optional Microsoft TrOCR small handwritten model reads one English handwriting line at a time on CPU. It shares the TinyStyler Python environment. Install that environment first, then run the following from the project root.

```powershell
python scripts/setup_trocr.py
./scripts/start-studio.ps1
```

The installer verifies the pinned Hugging Face files before use. The launcher enables the worker when it finds its local weights and interpreter. Uploaded handwriting stays on this machine. The upstream model card identifies IAM fine-tuning and the single-line use case. Review the upstream code, dataset and weight terms for your distribution context. [Model card](https://huggingface.co/microsoft/trocr-small-handwritten)

During enrollment, recognition supplies evidence for transcript alignment. The user reviews uncertain associations. During DiffBrush export, exact text agreement passes the initial line. Each disagreement triggers one new candidate with a different seed. The renderer compares character edit distances to the approved line, retains the closer transcription, and reports unresolved line numbers. This comparison includes case, punctuation and spaces. Recognition errors can trigger extra work or flag a visually correct line. Wording review and final visual inspection remain important.

The standalone worker supports batch reading of local files. Run this in PowerShell from the project root after installing the weights and generating the line in the DiffBrush guide.

```powershell
'{"images":["outputs/diffbrush-smoke/line.png"]}' | outputs/tinystyler/venv/Scripts/python scripts/trocr.py read
```

On the project laptop, the recognizer returned “The quick brown fox returns home today .” for the local qualification sample. The intended line ends with “today.”. This example illustrates the conservative punctuation check.
