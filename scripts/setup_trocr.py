"""Install the optional offline handwriting recognizer using pinned, verified files."""
from pathlib import Path
from setup_tinystyler import download_models

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1] / "weights" / "trocr"
    files = ["config.json", "preprocessor_config.json", "generation_config.json",
             "sentencepiece.bpe.model", "tokenizer_config.json", "special_tokens_map.json",
             "pytorch_model.bin"]
    download_models([("microsoft/trocr-small-handwritten",
                      "b4648cfa171985a6745f37ddd637e98c0da958ac", ".", files)], root)
