"""Conservative, offline spelling and contraction preferences from authored examples."""
import re

VARIANTS = (
    ("colour", "color"), ("colours", "colors"), ("favourite", "favorite"),
    ("organise", "organize"), ("organised", "organized"), ("centre", "center"),
    ("travelling", "traveling"), ("behaviour", "behavior"), ("neighbour", "neighbor"),
    ("cannot", "can't"), ("do not", "don't"), ("does not", "doesn't"),
    ("did not", "didn't"), ("is not", "isn't"), ("are not", "aren't"),
    ("was not", "wasn't"), ("were not", "weren't"), ("I am", "I'm"),
    ("I have", "I've"), ("I will", "I'll"), ("we are", "we're"),
    ("we have", "we've"), ("we will", "we'll"), ("you are", "you're"),
)
PROTECTED = re.compile(r'(`[^`\n]*`|"[^"\n]*"|“[^”\n]*”|https?://\S+|[\w.+-]+@[\w.-]+|\b\S*[\d_/\\]\S*)')


def _pattern(form):
    return re.compile(r"(?<![\w'-])" + re.escape(form) + r"(?![\w'-])", re.IGNORECASE)


def _blocks(text):
    return PROTECTED.split(text)


def rewrite(text, examples):
    """Use a variant only when it appears more often in the writer's samples."""
    evidence = "\n".join(" ".join(_blocks(example)[::2]) for example in examples).replace("’", "'")
    blocks = _blocks(text)
    for left, right in VARIANTS:
        left_pattern, right_pattern = _pattern(left), _pattern(right)
        left_count = len(left_pattern.findall(evidence))
        right_count = len(right_pattern.findall(evidence))
        if left_count == right_count:
            continue
        pattern, preferred = (right_pattern, left) if left_count > right_count else (left_pattern, right)

        def replace(match):
            original = match.group()
            if original.isupper():
                return preferred.upper()
            if original[0].isupper():
                return preferred[0].upper() + preferred[1:]
            return preferred

        for i in range(0, len(blocks), 2):
            blocks[i] = pattern.sub(replace, blocks[i])
    return "".join(blocks)


def review_warnings(source, proposal):
    """Surface observable changes for review before printing a proposed rewrite."""
    warnings = []
    facts = (
        (r"\b\d+(?:[.,:/-]\d+)*\b", "Numbers or dates changed."),
        (r'https?://[^\s]+|[\w.+-]+@[\w.-]+|"[^"\n]*"|“[^”\n]*”',
         "A link, address, or quotation changed."),
    )
    for pattern, message in facts:
        if sorted(re.findall(pattern, source)) != sorted(re.findall(pattern, proposal)):
            warnings.append(message)
    for pattern, message in (
        (r"\b(?:no|never|without|neither|cannot|not)\b|n['’]t\b", "Check whether the meaning of a negative statement changed."),
        (r"\b(?:perhaps|possibly|maybe|might|probably|i think|i believe)\b", "The level of certainty may have changed."),
    ):
        if len(re.findall(pattern, source, re.I)) != len(re.findall(pattern, proposal, re.I)):
            warnings.append(message)
    sentences = re.split(r"(?<=[.!?])\s+|\n+", source.strip())
    if len(sentences) > 1:
        proposed_words = set(re.findall(r"[a-z]{3,}", proposal.lower()))
        for sentence in sentences:
            words = set(re.findall(r"[a-z]{3,}", sentence.lower())) - {"the", "and", "for", "with"}
            if len(words) >= 3 and words.isdisjoint(proposed_words):
                warnings.append("A source sentence may be missing. Compare the suggestion with the original.")
                break
    return warnings
