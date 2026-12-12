# Eruku comparison

In the local comparison the released model produced an image whose OCR read “1 0” for “The train leaves at noon.” The studio therefore leaves Eruku disabled by default. The following setup is for reproducing the comparison. An explicitly configured WRITING_HAND_ERUKU_COMMAND JSON argument array enables it as a scored alternative.

To use this optional worker with the studio, install its dependencies into the existing DiffBrush environment on the workspace drive:

```powershell
outputs/diffbrush-venv/Scripts/python -m pip install --extra-index-url https://download.pytorch.org/whl/cpu -r requirements/eruku-cpu.txt
python scripts/eruku/setup.py
./scripts/start-studio.ps1
```

The pinned, hash-verified release supplies Eruku's model implementation and weights. Its local adapter uses the enrolled image, the transcription of that image and the requested new text. It writes an image for each supplied manifest entry. The quality renderer can compare those images with DiffBrush outputs using the same offline TrOCR recognizer. All writer samples stay on the machine. [Released model](https://huggingface.co/blowing-up-groundhogs/eruku/tree/13f4f7501f0f1d7270da08fded134c57d3635705)
