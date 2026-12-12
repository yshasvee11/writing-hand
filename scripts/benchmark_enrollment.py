"""Time an end-to-end enrollment analysis in a fresh process on a synthetic page."""

import ctypes
import json
import sys
from io import BytesIO
from pathlib import Path
from time import perf_counter

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from writing_hand_enrollment.analysis import analyze_page


def peak_rss():
    if sys.platform == "win32":
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("faults", wintypes.DWORD),
                ("peak_working_set", ctypes.c_size_t),
                ("remaining", ctypes.c_size_t * 7),
            ]

        counters = Counters()
        counters.cb = ctypes.sizeof(counters)
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        handle = wintypes.HANDLE(kernel.GetCurrentProcess())
        if not ctypes.windll.psapi.GetProcessMemoryInfo(
            handle, ctypes.byref(counters), counters.cb
        ):
            raise ctypes.WinError()
        return counters.peak_working_set
    import resource

    scale = 1 if sys.platform == "darwin" else 1024
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * scale


def main():
    width, height = 1240, 1754
    image = Image.new("RGB", (width, height), "#fffef9")
    draw = ImageDraw.Draw(image)
    font = ImageFont.load_default(size=32)
    sentences = [
        "Today I walked to the small library near my home.",
        "Rain began to fall as the last bus left the square.",
        "At half past six we opened the door and went inside.",
    ] * 6
    for i, sentence in enumerate(sentences):
        draw.text((62 + i % 4, 70 + 78 * i), sentence, font=font, fill="#182331")
    buf = BytesIO()
    image.save(buf, format="PNG")
    source = buf.getvalue()
    start = perf_counter()
    result = analyze_page(source, "\n".join(sentences))
    seconds = perf_counter() - start
    print(
        json.dumps(
            {
                "fixture": "synthetic English single-column page",
                "dimensions": [width, height],
                "expected_lines": len(sentences),
                "detected_lines": len(result["lines"]),
                "elapsed_seconds": round(seconds, 3),
                "process_peak_rss_mib": round(peak_rss() / 1024**2, 1),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
