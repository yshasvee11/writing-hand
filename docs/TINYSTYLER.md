# TinyStyler local worker

The worker rewrites one paragraph with the official TinyStyler weights, the authors' T5 configuration and their style encoder. Enrollment excerpts stay on this machine. Setup downloads exact upstream revisions and verifies the file hashes. Subsequent requests use local files.

## Setup on Windows

From the repository root, run the commands in PowerShell with Python 3.12 available. The model artifacts occupy about 3.64 GB plus the Python environment. The setup script uses curl for resumable downloads. Re-run it after a network interruption to verify existing files and resume partial transfers.

```powershell
python -m venv outputs/tinystyler/venv
outputs/tinystyler/venv/Scripts/python -m pip install -r requirements/tinystyler.txt
python scripts/setup_tinystyler.py
'{"text":"The bus arrives at noon.","examples":["I usually head out around lunch.","I like to get there early."]}' | outputs/tinystyler/venv/Scripts/python scripts/tinystyler.py
```

The subprocess reads one UTF-8 JSON object from standard input, writes a JSON object containing the rewritten text to standard output, and signals failures with a nonzero exit code. The source limit is 512 model tokens. Supply one to 32 self-authored examples. The worker uses greedy decoding and mean-pooled style embeddings. Review generated wording before handing approved text to the handwriting worker.

To configure the application in the current PowerShell session, resolve both paths and encode them as a JSON command array.

```powershell
$env:WRITING_HAND_REWRITE_COMMAND = ConvertTo-Json -Compress -InputObject @(
    (Resolve-Path outputs/tinystyler/venv/Scripts/python.exe).Path,
    (Resolve-Path scripts/tinystyler.py).Path
)
```

Implementation references include the official architecture, weights, tokenizer and style encoder. [TinyStyler](https://huggingface.co/tinystyler/tinystyler/tree/2a879107b2ec342e57170b82cdc344d5179fa32b) · [T5](https://huggingface.co/google/t5-v1_1-large/tree/a98b0fcd0b8137ded40cdf0c0cf0ee884e7c9726) · [Style encoder](https://huggingface.co/AnnaWegmann/Style-Embedding/tree/d7d0f5ca829316a8f5695e49dfce80b86db5e76c)

## Verified machine run

On 11 December 2026, the worker completed the example above using Windows, Python 3.12, an AMD Ryzen 5 150 CPU, and 16.37 GB installed physical memory. All downloaded files passed integrity checks. Wall time was 19.27 seconds including Python startup, model loading and generation. The response was "I think the bus comes at noon." It preserved the time but introduced uncertainty, so the product presents generated wording for user review. This single short-input measurement establishes local compatibility. Measure latency on representative essay paragraphs separately.
