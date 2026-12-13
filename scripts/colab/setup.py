import hashlib
import subprocess

upstream = work / "DiffBrush"
weights = work / "weights/diffbrush"
runtime_python = work / "env/bin/python"


def run(*args):
    subprocess.run(list(map(str, args)), check=True)


def verified(path, digest):
    if not path.is_file():
        return False
    with path.open("rb") as stream:
        checksum = hashlib.sha256()
        for chunk in iter(lambda: stream.read(2**20), b""):
            checksum.update(chunk)
    return checksum.hexdigest() == digest


if any(row.get("image") and not row["genuine"] for row in job["rows"]):
    import torch
    if not torch.cuda.is_available():
        raise RuntimeError("Select a GPU under Runtime → Change runtime type, reconnect, then run all cells.")
    print("Using", torch.cuda.get_device_name(0))
    run(sys.executable, "-m", "venv", "--system-site-packages", runtime_python.parents[1])
    run(runtime_python, "-m", "pip", "install", "diffusers==0.35.1", "transformers==4.55.4",
        "huggingface-hub>=0.34,<1", "einops", "omegaconf", "gdown", "sentencepiece")
    if not upstream.exists():
        run("git", "clone", "https://github.com/dailenson/DiffBrush.git", upstream)
    run("git", "-C", upstream, "checkout", "--force", "da9addc1140bdfec463b2d41a974a0a392f80798")
    run("git", "-C", upstream, "apply", work / "scripts/diffbrush/cpu.patch")
    weights.mkdir(parents=True, exist_ok=True)
    checkpoint = weights / "DiffBrush-ckpt.pt"
    digest = "ed0d6059a3b0a68c18476c02ba2410d607fc478eaead597faa2483406c0082fa"
    if not verified(checkpoint, digest):
        run(runtime_python, "-m", "gdown", "1EWzBmLtnQ42cTf3k_CYQ-nF3RXCb35I6", "-O", checkpoint)
        if not verified(checkpoint, digest):
            raise ValueError("DiffBrush checkpoint failed its integrity check.")
    vae = weights / "vae"
    vae.mkdir(exist_ok=True)
    for name, digest in {
        "config.json": "786a7d21647ddea6a04b9675c03d3cb45e90a2f3c6da5fbda2c54ade040036de",
        "diffusion_pytorch_model.safetensors": "a2b5134f4dbc140d9c11f11cba3233099e00af40f262f136c691fb7d38d2194c",
    }.items():
        if not verified(vae / name, digest):
            run("curl", "-fLsS", "--retry", "3", "-o", vae / name,
                "https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/vae/" + name)
            if not verified(vae / name, digest):
                raise ValueError(f"VAE integrity check failed for {name}")
    run(runtime_python, work / "scripts/setup_trocr.py")
