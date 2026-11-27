"""Text normalization for parsed PDF content.

Handles: running headers/footers, ligatures, dashes, line-break hyphenation,
whitespace collapse.
"""

from __future__ import annotations

import re

_LIGATURES = {
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "ﬀ": "ff",
}

_RUNNING_HEADER_PATTERNS = [
    re.compile(r"^CLINICAL STATEMENTS\s*\n?\s*AND GUIDELINES\s*$", re.MULTILINE),
    re.compile(r"^CLINICAL STATEMENTS\s*$", re.MULTILINE),
    re.compile(r"^AND GUIDELINES\s*$", re.MULTILINE),
    re.compile(r"^Richards et al\s*$", re.MULTILINE),
    re.compile(r"^Prabhakaran et al\s*$", re.MULTILINE),
    re.compile(r"^Bushnell et al\s*$", re.MULTILINE),
    re.compile(r"^Whitaker-Hilbig\s*$", re.MULTILINE),
    re.compile(r"^\d{4} Stroke Rehab and Recovery Guideline\s*$", re.MULTILINE),
    re.compile(r"^\d{4} Stroke (?:Rehab|AIS|Primary Prevention)[\w\s]*Guideline\s*$", re.MULTILINE),
    re.compile(
        r"^Stroke\.\s*\d{4};\d+:e\d+.e\d+\.\s*DOI:\s*10\.\d+/[\w.]+\s*$",
        re.MULTILINE,
    ),
    re.compile(r"^e\d+\s+TBD \d{4}\s*$", re.MULTILINE),
    re.compile(r"^TBD \d{4}\s+e\d+\s*$", re.MULTILINE),
    re.compile(
        r"^Stroke is available at www\.ahajournals\.org/journal/str\s*$",
        re.MULTILINE,
    ),
]

_HYPHEN_LINEBREAK = re.compile(r"(\w)-\n(\w)")
_MULTI_NEWLINE = re.compile(r"\n{3,}")
_MULTI_SPACE = re.compile(r"[ \t]{2,}")


def normalize(text: str) -> str:
    for src, dst in _LIGATURES.items():
        text = text.replace(src, dst)

    text = text.replace("–", "-")  # en-dash
    text = text.replace("—", " -- ")  # em-dash
    text = text.replace("‘", "'").replace("’", "'")
    text = text.replace("“", '"').replace("”", '"')
    text = text.replace(" ", " ")  # em-space
    text = text.replace(" ", " ")  # non-breaking space

    for pat in _RUNNING_HEADER_PATTERNS:
        text = pat.sub("", text)

    text = _HYPHEN_LINEBREAK.sub(r"\1\2", text)
    text = _MULTI_NEWLINE.sub("\n\n", text)
    text = _MULTI_SPACE.sub(" ", text)

    return text.strip()
