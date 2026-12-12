"""Choose a confirmed writer line or assemble a reference from enrolled words."""

from io import BytesIO

from PIL import Image, ImageOps


def _features(text):
    words = text.split()
    chars = set("".join(words))
    pairs = {word[i : i + 2] for word in words for i in range(len(word) - 1)}
    return chars, pairs


def _coverage(target_chars, target_pairs, chars, pairs):
    return len(target_chars & chars) / max(1, len(target_chars)) + len(
        target_pairs & pairs
    ) / max(1, len(target_pairs))


def _png(image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return buffer.getvalue()


def _fit_line(raw):
    # DiffBrush normalizes the reference to height 64 and truncates past 1024 px.
    # Long original lines retain their final letters by centering the whole crop.
    with Image.open(BytesIO(raw)) as source:
        if source.width <= 16 * source.height:
            return raw
        line = source.convert("L")
    line.thumbnail((1024, 64), Image.Resampling.LANCZOS)
    canvas = Image.new("L", (1024, 64), 255)
    canvas.paste(line, (0, (64 - line.height) // 2))
    return _png(canvas)


def _word_image(raw):
    with Image.open(BytesIO(raw)) as image:
        gray = image.convert("L")
    bounds = (
        ImageOps.invert(gray).point(lambda pixel: 255 if pixel >= 80 else 0).getbbox()
    )
    if bounds:
        gray = gray.crop(bounds)
    ratio = min(48 / gray.height, 560 / gray.width)
    return gray.resize(
        (max(1, round(gray.width * ratio)), max(1, round(gray.height * ratio))),
        Image.Resampling.LANCZOS,
    )


def labeled_reference(
    target: str, samples: dict[str, bytes], lines: list[tuple[str, bytes]]
) -> tuple[str, bytes]:
    """Prefer full observed lines. Select character and within-word bigram evidence."""
    target_chars, target_pairs = _features(target)
    if lines:

        def line_score(row):
            text = row[0]
            return (
                _coverage(target_chars, target_pairs, *_features(text)),
                -abs(len(text) - len(target)),
                text,
            )

        text, image = max(lines, key=line_score)
        return text, _fit_line(image)
    if not samples:
        raise ValueError("Enroll a handwriting sample before generating a page.")
    if len(samples) == 1:
        text, image = next(iter(samples.items()))
        return text, _fit_line(image)
    # Keep adding complementary examples in deterministic order. Capping the
    # number controls how far each word must be downsampled to fit the worker.
    remaining = set(samples)
    uncovered_chars, uncovered_pairs = set(target_chars), set(target_pairs)
    selected = []
    labels = []
    features = {word: _features(word) for word in samples}
    while remaining and len(selected) < 6:
        word = max(
            remaining,
            key=lambda t: (
                _coverage(uncovered_chars, uncovered_pairs, *features[t]),
                _coverage(target_chars, target_pairs, *features[t]),
                len(t),
                t,
            ),
        )
        selected.append(_word_image(samples[word]))
        labels.append(word)
        remaining.remove(word)
        chars, pairs = features[word]
        uncovered_chars -= chars
        uncovered_pairs -= pairs
        if len(selected) >= 3 and not (uncovered_chars or uncovered_pairs):
            break
    gap = 16
    strip = Image.new(
        "L", (sum(word.width for word in selected) + (len(selected) + 1) * gap, 64), 255
    )
    x = gap
    for word in selected:
        strip.paste(word, (x, 54 - word.height))
        x += word.width + gap
    return " ".join(labels), _fit_line(_png(strip))


def select_reference(target, samples, lines):
    return labeled_reference(target, samples, lines)[1]
