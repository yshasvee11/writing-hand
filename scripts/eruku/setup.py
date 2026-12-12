"""Install Eruku's pinned, verified inference artifacts on the workspace drive."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from setup_tinystyler import download_models

ROOT = Path(__file__).resolve().parents[2] / "weights" / "eruku"
MODELS = [
    ("blowing-up-groundhogs/eruku", "13f4f7501f0f1d7270da08fded134c57d3635705", "release",
     ["modeling_eruku.py", "configuration_eruku.py", "config.json", "pytorch_model.bin"]),
    ("google-t5/t5-large", "150ebc2c4b72291e770f58e6057481c8d2ed331a", "t5", ["config.json"]),
    ("google/byt5-small", "68377bdc18a2ffec8a0533fef03b1c513a4dd49d", "tokenizer",
     ["config.json", "special_tokens_map.json", "tokenizer_config.json"]),
    ("blowing-up-groundhogs/emuru_vae", "139f13a8ba9de13c318266c34bcaf71f9b877df4", "vae",
     ["config.json", "diffusion_pytorch_model.safetensors"]),
]

if __name__ == "__main__":
    download_models(MODELS, ROOT)
