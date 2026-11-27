"""Section-aware chunker.

Rules from corpus-spec.md §5:
- 350-650 tokens, target ~500, 10-15% overlap
- Never split a recommendation statement (including its grade line)
- Never split a table row/caption
- Never split a numbered list item
- If a unit exceeds chunk size, split on sentence boundaries
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass

from .parser import Section

TARGET_TOKENS = 500
MIN_TOKENS = 350
MAX_TOKENS = 650
OVERLAP_RATIO = 0.12


@dataclass
class Chunk:
    text: str
    token_count: int
    chunk_hash: str
    section_path: str
    section_heading: str
    page_from: int
    page_to: int
    ordinal: int
    is_recommendation: bool = False


def estimate_tokens(text: str) -> int:
    """Rough token estimate: word count * 1.3 for English clinical text."""
    words = len(text.split())
    return max(1, int(words * 1.3))


def _hash_chunk(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


# Recommendation block: starts with COR/LOE header or numbered recommendation
_REC_BLOCK_START = re.compile(
    r"^(?:COR\s*\n\s*LOE\s*\n\s*Recommendation|"
    r"Recommendations?\s+for\s+)",
    re.MULTILINE | re.IGNORECASE,
)

# Numbered list items: "1. For persons with...", "   2. In patients..."
_NUMBERED_ITEM = re.compile(r"^\s*\d+\.\s+", re.MULTILINE)

# Sentence boundary (conservative: period + space + uppercase)
_SENTENCE_BOUNDARY = re.compile(r"(?<=[.!?])\s+(?=[A-Z])")


def _split_into_blocks(text: str) -> list[str]:
    """Split section text into atomic blocks that should not be broken further.

    Atomic blocks: recommendation statements (COR+LOE+text), numbered list items,
    table rows, paragraphs.
    """
    blocks: list[str] = []
    lines = text.split("\n")
    current: list[str] = []
    in_rec_block = False

    for line in lines:
        stripped = line.strip()

        # Detect recommendation block boundaries
        if _REC_BLOCK_START.match(stripped):
            if current:
                blocks.append("\n".join(current))
                current = []
            in_rec_block = True
            current.append(line)
            continue

        # In a recommendation block, each numbered item is atomic
        if in_rec_block:
            if _NUMBERED_ITEM.match(stripped) and current:
                # Check if the current block has a recommendation already
                current_text = "\n".join(current)
                if _NUMBERED_ITEM.search(current_text.split("\n", 1)[-1] if "\n" in current_text else ""):
                    blocks.append(current_text)
                    current = [line]
                    continue

            if stripped == "" and current:
                # Double newline = end of recommendation block
                blocks.append("\n".join(current))
                current = []
                in_rec_block = False
                continue

            current.append(line)
            continue

        # Regular paragraph splitting
        if stripped == "":
            if current:
                blocks.append("\n".join(current))
                current = []
        else:
            current.append(line)

    if current:
        blocks.append("\n".join(current))

    return [b.strip() for b in blocks if b.strip()]


def _merge_small_blocks(blocks: list[str]) -> list[str]:
    """Merge consecutive small blocks that are below minimum size."""
    if not blocks:
        return blocks

    merged: list[str] = []
    buffer = blocks[0]

    for block in blocks[1:]:
        combined = buffer + "\n\n" + block
        if estimate_tokens(buffer) < MIN_TOKENS and estimate_tokens(combined) <= MAX_TOKENS:
            buffer = combined
        else:
            merged.append(buffer)
            buffer = block

    merged.append(buffer)
    return merged


_FALLBACK_SPLIT = re.compile(r"(?<=[.;])\s+")


def _split_oversized(text: str) -> list[str]:
    """Split text that exceeds MAX_TOKENS on sentence boundaries."""
    if estimate_tokens(text) <= MAX_TOKENS:
        return [text]

    # Try sentence boundaries first, fall back to period/semicolon
    sentences = _SENTENCE_BOUNDARY.split(text)
    if len(sentences) <= 1:
        sentences = _FALLBACK_SPLIT.split(text)
    # Last resort: split on any newline
    if len(sentences) <= 1:
        sentences = text.split("\n")

    result: list[str] = []
    current: list[str] = []
    current_tokens = 0

    for sent in sentences:
        sent = sent.strip()
        if not sent:
            continue
        sent_tokens = estimate_tokens(sent)
        if current_tokens + sent_tokens > MAX_TOKENS and current:
            result.append(" ".join(current))
            overlap_budget = int(TARGET_TOKENS * OVERLAP_RATIO)
            overlap: list[str] = []
            overlap_tokens = 0
            for s in reversed(current):
                st = estimate_tokens(s)
                if overlap_tokens + st > overlap_budget:
                    break
                overlap.insert(0, s)
                overlap_tokens += st
            current = overlap + [sent]
            current_tokens = overlap_tokens + sent_tokens
        else:
            current.append(sent)
            current_tokens += sent_tokens

    if current:
        result.append(" ".join(current))

    return result


def chunk_section(section: Section, start_ordinal: int = 0) -> list[Chunk]:
    """Chunk a single section into pieces respecting atomic boundaries."""
    blocks = _split_into_blocks(section.text)
    blocks = _merge_small_blocks(blocks)

    chunks: list[Chunk] = []
    ordinal = start_ordinal

    for block in blocks:
        is_rec = bool(_REC_BLOCK_START.search(block))

        pieces = _split_oversized(block)
        for piece in pieces:
            token_count = estimate_tokens(piece)
            chunks.append(
                Chunk(
                    text=piece,
                    token_count=token_count,
                    chunk_hash=_hash_chunk(piece),
                    section_path=section.section_path,
                    section_heading=section.heading,
                    page_from=section.page_from,
                    page_to=section.page_to,
                    ordinal=ordinal,
                    is_recommendation=is_rec,
                )
            )
            ordinal += 1

    return chunks


def chunk_document(sections: list[Section]) -> list[Chunk]:
    """Chunk all sections of a parsed document."""
    all_chunks: list[Chunk] = []
    ordinal = 0

    for section in sections:
        section_chunks = chunk_section(section, start_ordinal=ordinal)
        all_chunks.extend(section_chunks)
        ordinal += len(section_chunks)

    return all_chunks
