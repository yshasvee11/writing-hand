"""Download immutable TinyStyler model artifacts and verify each file before use."""
import hashlib
import os
from pathlib import Path
import subprocess
import urllib.request
import json

ROOT = Path(__file__).resolve().parents[1] / "weights" / "tinystyler"
MODELS = [
    ("google/t5-v1_1-large", "a98b0fcd0b8137ded40cdf0c0cf0ee884e7c9726", "base",
     ["config.json", "spiece.model", "special_tokens_map.json", "tokenizer_config.json"]),
    ("AnnaWegmann/Style-Embedding", "d7d0f5ca829316a8f5695e49dfce80b86db5e76c", "encoder",
     ["config.json", "pytorch_model.bin", "tokenizer.json", "merges.txt", "vocab.json",
      "tokenizer_config.json", "special_tokens_map.json", "1_Pooling/config.json", "modules.json",
      "sentence_bert_config.json", "config_sentence_transformers.json"]),
    ("tinystyler/tinystyler", "2a879107b2ec342e57170b82cdc344d5179fa32b", "generator",
     ["tinystyler_model_weights.pt"]),
]


def verify(path, metadata):
    if not path.is_file() or path.stat().st_size != metadata["size"]:
        return False
    if metadata.get("lfs"):
        with path.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == metadata["lfs"]["sha256"]
    data = path.read_bytes()
    digest = hashlib.sha1(f"blob {len(data)}\0".encode() + data).hexdigest()
    return digest == metadata["blobId"]


def download_models(models, root):
    for repo, revision, folder, files in models:
        with urllib.request.urlopen(f"https://huggingface.co/api/models/{repo}/revision/{revision}?blobs=true", timeout=30) as response:
            metadata = {row["rfilename"]: row for row in json.load(response)["siblings"]}
        for name in files:
            dest = root / folder / name
            dest.parent.mkdir(parents=True, exist_ok=True)
            if verify(dest, metadata[name]):
                continue
            temp = dest.with_suffix(dest.suffix + ".part")
            print(f"Downloading {repo}/{name}", flush=True)
            subprocess.run(["curl", "--fail", "--location", "--retry", "3", "--silent",
                            "--show-error", "--continue-at", "-", "--output", str(temp),
                            f"https://huggingface.co/{repo}/resolve/{revision}/{name}?download=true"], check=True)
            if not verify(temp, metadata[name]):
                raise ValueError(f"Integrity check failed for {name}")
            os.replace(temp, dest)


if __name__ == "__main__":
    download_models(MODELS, ROOT)
