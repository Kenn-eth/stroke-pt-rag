"""PDF parser: extract structured text with section hierarchy.

Uses PyMuPDF for text extraction. Produces a list of Section objects
preserving the guideline's heading structure.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import fitz  # PyMuPDF

from .normalizer import normalize


@dataclass
class Section:
    section_path: str
    heading: str
    ordinal: int
    level: int  # 0 = root, 1 = major (§1), 2 = sub (§1.1), etc.
    page_from: int
    page_to: int
    text: str
    children: list[Section] = field(default_factory=list)


@dataclass
class ParsedDocument:
    source_id: str
    file_path: str
    page_count: int
    total_chars: int
    sections: list[Section]
    parse_warnings: list[str] = field(default_factory=list)


# Matches major headings: "1. INTRODUCTION", "5. SENSORIMOTOR IMPAIRMENTS AND"
_MAJOR_HEADING = re.compile(
    r"^(\d+)\.\s+([A-Z][A-Z\s,/&():-]+)$", re.MULTILINE
)

# Matches subsection headings: "2.1. Organization of Poststroke Rehabilitation"
_SUB_HEADING = re.compile(
    r"^(\d+\.\d+)\.\s+(.{5,120})$", re.MULTILINE
)

# Matches recommendation block headers
_REC_HEADER = re.compile(
    r"^Recommendations?\s+for\s+.{5,120}$", re.MULTILINE | re.IGNORECASE
)


def _extract_page_texts(doc: fitz.Document) -> list[str]:
    texts = []
    for page in doc:
        raw = page.get_text()
        texts.append(normalize(raw))
    return texts


def _is_toc_page(text: str) -> bool:
    """Detect TOC pages by counting dot-leader patterns."""
    dot_leaders = len(re.findall(r"\. \. \.", text))
    eXXX_markers = len(re.findall(r"eXXX", text))
    return dot_leaders > 3 or eXXX_markers > 3


def _find_headings(
    page_texts: list[str],
) -> list[tuple[int, str, str, int]]:
    """Find all headings with (page_index, section_number, title, level)."""
    headings: list[tuple[int, str, str, int]] = []
    seen: set[tuple[str, str]] = set()

    for page_idx, text in enumerate(page_texts):
        # Skip TOC pages — they contain heading text that isn't the real section
        if _is_toc_page(text):
            continue

        for m in _MAJOR_HEADING.finditer(text):
            title = m.group(2).strip()
            if ". . ." in title or len(title) < 5:
                continue
            key = (m.group(1), title[:30])
            if key not in seen:
                seen.add(key)
                headings.append((page_idx, m.group(1), title, 1))

        for m in _SUB_HEADING.finditer(text):
            title = m.group(2).strip()
            if ". . ." in title or len(title) < 5:
                continue
            # Skip lines that are clearly TOC remnants (contain eXXX or dot leaders)
            if "eXXX" in title or "..." in title:
                continue
            key = (m.group(1), title[:30])
            if key not in seen:
                seen.add(key)
                headings.append((page_idx, m.group(1), title, 2))

    headings.sort(key=lambda h: (h[0], h[3], h[1]))
    return headings


def _assign_text_to_sections(
    headings: list[tuple[int, str, str, int]],
    page_texts: list[str],
) -> list[Section]:
    """Split page text into sections based on heading positions."""
    if not headings:
        full_text = "\n\n".join(page_texts)
        return [
            Section(
                section_path="0",
                heading="Full Document",
                ordinal=0,
                level=0,
                page_from=1,
                page_to=len(page_texts),
                text=full_text,
            )
        ]

    full_text = ""
    page_offsets: list[int] = []
    for pt in page_texts:
        page_offsets.append(len(full_text))
        full_text += pt + "\n\n"

    heading_positions: list[tuple[int, str, str, int]] = []
    for page_idx, sec_num, title, level in headings:
        page_text = page_texts[page_idx]
        if level == 1:
            pat = re.compile(re.escape(sec_num) + r"\.\s+" + re.escape(title[:20]))
        else:
            pat = re.compile(re.escape(sec_num) + r"\.\s+" + re.escape(title[:20]))

        match = pat.search(page_text)
        if match:
            pos = page_offsets[page_idx] + match.start()
            heading_positions.append((pos, sec_num, title, level))

    heading_positions.sort(key=lambda h: h[0])

    # Deduplicate by position (within 50 chars = same heading)
    deduped: list[tuple[int, str, str, int]] = []
    for hp in heading_positions:
        if not deduped or hp[0] - deduped[-1][0] > 50:
            deduped.append(hp)
    heading_positions = deduped

    sections: list[Section] = []
    for i, (pos, sec_num, title, level) in enumerate(heading_positions):
        end_pos = heading_positions[i + 1][0] if i + 1 < len(heading_positions) else len(full_text)
        sec_text = full_text[pos:end_pos].strip()

        page_from = 1
        page_to = len(page_texts)
        for pi, offset in enumerate(page_offsets):
            if offset <= pos:
                page_from = pi + 1
            if offset <= end_pos:
                page_to = pi + 1

        sections.append(
            Section(
                section_path=f"{sec_num}. {title}",
                heading=title,
                ordinal=len(sections),
                level=level,
                page_from=page_from,
                page_to=page_to,
                text=sec_text,
            )
        )

    return sections


def parse_pdf(file_path: str | Path, source_id: str) -> ParsedDocument:
    """Parse a PDF into structured sections."""
    file_path = Path(file_path)
    doc = fitz.open(str(file_path))
    warnings_list: list[str] = []

    page_texts = _extract_page_texts(doc)
    page_count = doc.page_count
    total_chars = sum(len(t) for t in page_texts)
    doc.close()

    low_text_pages = [i + 1 for i, t in enumerate(page_texts) if len(t) < 100]
    if low_text_pages:
        warnings_list.append(
            f"Low-text pages (<100 chars): {low_text_pages[:10]}"
        )

    headings = _find_headings(page_texts)
    sections = _assign_text_to_sections(headings, page_texts)

    return ParsedDocument(
        source_id=source_id,
        file_path=str(file_path),
        page_count=page_count,
        total_chars=total_chars,
        sections=sections,
        parse_warnings=warnings_list,
    )
