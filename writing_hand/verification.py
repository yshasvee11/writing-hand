"""Select the closest OCR transcription among an initial line and one retry."""

from concurrent.futures import CancelledError
import time
import json
import os
from pathlib import Path
import subprocess


def edit_distance(a, b):
    row = list(range(len(b) + 1))
    for i, left in enumerate(a, 1):
        new_row = [i]
        for j, right in enumerate(b, 1):
            new_row.append(
                min(row[j] + 1, new_row[-1] + 1, row[j - 1] + (left != right))
            )
        row = new_row
    return row[-1]


def run_worker(args, *, stop=None, **options):
    if stop is None:
        return subprocess.run(args, **options)
    if stop.is_set():
        raise CancelledError()
    timeout = options.pop("timeout")
    data = options.pop("input", None)
    options.pop("check")
    options.pop("capture_output")
    deadline = time.monotonic() + timeout
    with subprocess.Popen(
        args,
        stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        **options,
    ) as child:
        try:
            while True:
                if stop.is_set():
                    raise CancelledError()
                if time.monotonic() >= deadline:
                    raise subprocess.TimeoutExpired(args, timeout)
                try:
                    stdout, stderr = child.communicate(input=data, timeout=0.25)
                    break
                except subprocess.TimeoutExpired:
                    data = None
            result = subprocess.CompletedProcess(args, child.returncode, stdout, stderr)
            result.check_returncode()
            return result
        finally:
            if child.poll() is None:
                if os.name == "nt":
                    # The venv launcher can own a separate Python inference process.
                    subprocess.run(["taskkill", "/PID", str(child.pid), "/T", "/F"],
                                   capture_output=True, check=False)
                if child.poll() is None:
                    child.kill()
                child.communicate()


def _recognize(command, items, stop=None):
    process = run_worker(
        [*command, "read"],
        stop=stop,
        input=json.dumps({"images": [i["output"] for i in items]}),
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=True,
        timeout=120 + 40 * len(items),
    )
    result = json.loads(process.stdout)
    if (
        not isinstance(result, list)
        or len(result) != len(items)
        or any(not isinstance(s, str) for s in result)
    ):
        raise ValueError("The handwriting recognizer returned an invalid line list.")
    return result


def render_verified(command, manifest, items, ocr_command, stop=None):
    def render(path, count, *options):
        run_worker(
            [*command, "--manifest", str(path), *options],
            stop=stop,
            check=True,
            capture_output=True,
            timeout=180 + 180 * count,
        )

    render(manifest, len(items))
    if not ocr_command:
        return []
    recognized = _recognize(ocr_command, items, stop)
    retries = []
    originals = []
    for item, decoded in zip(items, recognized):
        distance = edit_distance(item["text"], decoded)
        if distance:
            output = Path(item["output"])
            retries.append(
                dict(item, output=str(output.with_name("retry-" + output.name)))
            )
            originals.append((output, distance))
    if not retries:
        return []
    second = manifest.with_name("retry.json")
    second.write_text(json.dumps(retries), encoding="utf-8")
    render(second, len(retries), "--seed", "1729")
    unresolved = []
    for item, (original, previous), decoded in zip(
        retries, originals, _recognize(ocr_command, retries, stop)
    ):
        distance = edit_distance(item["text"], decoded)
        if distance < previous:
            os.replace(item["output"], original)
        if distance:
            unresolved.append(int(original.stem.split("-")[-1]) + 1)
    return unresolved
