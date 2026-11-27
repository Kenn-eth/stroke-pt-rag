#!/usr/bin/env python3
"""Corpus ingestion CLI.

Usage:
    python scripts/ingest.py                          # parse all sources with PDFs
    python scripts/ingest.py --source aha-2026-rehab  # parse one source
    python scripts/ingest.py --stats-only             # just print stats, no JSON output

Reads corpus/manifests/sources.yaml, parses PDFs from corpus/raw/,
chunks them, and writes output to corpus/parsed/.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "corpus" / "manifests" / "sources.yaml"
CORPUS_DIR = ROOT / "corpus"
OUTPUT_DIR = ROOT / "corpus" / "parsed"

sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.ingestion.parser import parse_pdf  # noqa: E402
from app.ingestion.chunker import chunk_document, estimate_tokens  # noqa: E402


def load_manifest() -> list[dict]:
    with open(MANIFEST) as f:
        return yaml.safe_load(f)


def compute_checksum(file_path: Path) -> str:
    h = hashlib.sha256()
    with open(file_path, "rb") as f:
        for block in iter(lambda: f.read(8192), b''):
            h.update(block)
    return f"sha256:{h.hexdigest()}"


def process_source(source: dict, stats_only: bool = False) -> dict | None:
    source_id = source["id"]
    file_rel = source.get("file", "")
    file_path = CORPUS_DIR / file_rel

    if not file_path.exists():
        print(f"  SKIP {source_id}: file not found ({file_path})")
        return None

    checksum = compute_checksum(file_path)
    print(f"\n{'='*70}")
    print(f"  Source: {source_id}")
    print(f"  File:   {file_path.name} ({file_path.stat().st_size / 1024 / 1024:.1f} MB)")
    print(f"  SHA256: {checksum}")

    parsed = parse_pdf(file_path, source_id)
    print(f"  Pages:  {parsed.page_count}")
    print(f"  Chars:  {parsed.total_chars:,}")
    print(f"  Sections: {len(parsed.sections)}")

    if parsed.parse_warnings:
        for w in parsed.parse_warnings:
            print(f"  WARNING: {w}")

    # Print section map
    print(f"\n  Section map:")
    for sec in parsed.sections[:30]:
        indent = "    " * sec.level
        tokens = estimate_tokens(sec.text)
        print(f"    {indent}{sec.section_path} (p{sec.page_from}-{sec.page_to}, ~{tokens} tok)")
    if len(parsed.sections) > 30:
        print(f"    ... and {len(parsed.sections) - 30} more sections")

    # Chunk
    chunks = chunk_document(parsed.sections)
    total_tokens = sum(c.token_count for c in chunks)
    rec_chunks = [c for c in chunks if c.is_recommendation]
    under = [c for c in chunks if c.token_count < 350]
    over = [c for c in chunks if c.token_count > 650]

    print(f"\n  Chunk stats:")
    print(f"    Total chunks:        {len(chunks)}")
    print(f"    Total tokens:        {total_tokens:,}")
    print(f"    Avg tokens/chunk:    {total_tokens // max(len(chunks), 1)}")
    print(f"    Min tokens:          {min(c.token_count for c in chunks) if chunks else 0}")
    print(f"    Max tokens:          {max(c.token_count for c in chunks) if chunks else 0}")
    print(f"    Recommendation chunks: {len(rec_chunks)}")
    print(f"    Under 350 tokens:    {len(under)}")
    print(f"    Over 650 tokens:     {len(over)}")

    if over:
        print(f"\n  Oversized chunks (need attention):")
        for c in over[:5]:
            print(f"    [{c.ordinal}] {c.section_path[:50]} — {c.token_count} tok")

    # Token distribution histogram
    buckets = {"<200": 0, "200-349": 0, "350-500": 0, "501-650": 0, ">650": 0}
    for c in chunks:
        if c.token_count < 200:
            buckets["<200"] += 1
        elif c.token_count < 350:
            buckets["200-349"] += 1
        elif c.token_count <= 500:
            buckets["350-500"] += 1
        elif c.token_count <= 650:
            buckets["501-650"] += 1
        else:
            buckets[">650"] += 1

    print(f"\n  Token distribution:")
    for label, count in buckets.items():
        bar = "#" * min(count, 60)
        print(f"    {label:>8}: {count:4d}  {bar}")

    # Write output
    if not stats_only:
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        out_file = OUTPUT_DIR / f"{source_id}.json"

        output = {
            "source_id": source_id,
            "file": str(file_path.name),
            "checksum": checksum,
            "page_count": parsed.page_count,
            "total_chars": parsed.total_chars,
            "section_count": len(parsed.sections),
            "chunk_count": len(chunks),
            "total_tokens": total_tokens,
            "sections": [
                {
                    "section_path": s.section_path,
                    "heading": s.heading,
                    "ordinal": s.ordinal,
                    "level": s.level,
                    "page_from": s.page_from,
                    "page_to": s.page_to,
                    "char_count": len(s.text),
                }
                for s in parsed.sections
            ],
            "chunks": [
                {
                    "ordinal": c.ordinal,
                    "section_path": c.section_path,
                    "token_count": c.token_count,
                    "chunk_hash": c.chunk_hash,
                    "page_from": c.page_from,
                    "page_to": c.page_to,
                    "is_recommendation": c.is_recommendation,
                    "text": c.text,
                }
                for c in chunks
            ],
        }

        with open(out_file, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
        print(f"\n  Output: {out_file}")

    return {
        "source_id": source_id,
        "pages": parsed.page_count,
        "sections": len(parsed.sections),
        "chunks": len(chunks),
        "tokens": total_tokens,
        "recommendations": len(rec_chunks),
    }


def main():
    parser = argparse.ArgumentParser(description="Parse and chunk corpus sources")
    parser.add_argument("--source", help="Process a single source by ID")
    parser.add_argument("--stats-only", action="store_true", help="Print stats only, no JSON output")
    args = parser.parse_args()

    manifest = load_manifest()

    if args.source:
        sources = [s for s in manifest if s["id"] == args.source]
        if not sources:
            print(f"Source '{args.source}' not found in manifest")
            sys.exit(1)
    else:
        sources = manifest

    print(f"Corpus ingestion — {len(sources)} source(s)")

    results = []
    for source in sources:
        result = process_source(source, stats_only=args.stats_only)
        if result:
            results.append(result)

    if results:
        print(f"\n{'='*70}")
        print(f"SUMMARY")
        print(f"{'='*70}")
        print(f"{'Source':<30} {'Pages':>6} {'Sections':>9} {'Chunks':>7} {'Tokens':>8} {'Recs':>5}")
        print(f"{'-'*30} {'-'*6} {'-'*9} {'-'*7} {'-'*8} {'-'*5}")
        for r in results:
            print(
                f"{r['source_id']:<30} {r['pages']:>6} {r['sections']:>9} "
                f"{r['chunks']:>7} {r['tokens']:>8,} {r['recommendations']:>5}"
            )
        total_chunks = sum(r["chunks"] for r in results)
        total_tokens = sum(r["tokens"] for r in results)
        print(f"{'-'*30} {'-'*6} {'-'*9} {'-'*7} {'-'*8} {'-'*5}")
        print(f"{'TOTAL':<30} {'':>6} {'':>9} {total_chunks:>7} {total_tokens:>8,}")


if __name__ == "__main__":
    main()
