#!/usr/bin/env python3
"""Retrieval test CLI.

Usage:
    python scripts/retrieve.py "MCID for the Berg Balance Scale"
    python scripts/retrieve.py "mobilization after tPA" --top-k 5
    python scripts/retrieve.py --interactive
"""

from __future__ import annotations

import argparse
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "api"))

from app.rag.bm25 import get_index  # noqa: E402


def print_results(query: str, results: list, top_k: int = 10) -> None:
    print(f"\nQuery: {query}")
    print(f"Results: {len(results)}")
    print("=" * 70)

    for i, r in enumerate(results[:top_k]):
        rec_flag = " [REC]" if r.is_recommendation else ""
        print(
            f"\n  #{i+1}  score={r.score:.4f}  "
            f"source={r.source_id}  p{r.page_from}-{r.page_to}  "
            f"{r.token_count} tok{rec_flag}"
        )
        print(f"  Section: {r.section_path}")
        preview = r.text[:300].replace("\n", " ")
        print(f"  {textwrap.shorten(preview, 280)}")


def main():
    parser = argparse.ArgumentParser(description="Test retrieval against parsed corpus")
    parser.add_argument("query", nargs="?", help="Query string")
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--interactive", "-i", action="store_true")
    args = parser.parse_args()

    parsed_dir = ROOT / "corpus" / "parsed"
    print(f"Loading index from {parsed_dir}...")
    index = get_index(parsed_dir)
    print(f"Loaded {len(index.docs)} chunks, {len(index.df)} unique terms")

    if args.interactive:
        print("\nInteractive mode. Type a query, or 'q' to quit.\n")
        while True:
            try:
                query = input("query> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
            if not query or query.lower() == "q":
                break
            results = index.search(query, top_k=args.top_k)
            print_results(query, results, args.top_k)
            print()
    elif args.query:
        results = index.search(args.query, top_k=args.top_k)
        print_results(args.query, results, args.top_k)
    else:
        # Run a few demo queries
        demo_queries = [
            "What is the recommended dose for task-specific gait training?",
            "MCID for the Berg Balance Scale in chronic stroke",
            "mobilization after tPA timing",
            "CIMT upper extremity constraint-induced movement therapy",
            "blood pressure management acute stroke",
            "FES functional electrical stimulation foot drop",
            "fall prevention stroke rehabilitation",
            "dysphagia screening swallowing",
        ]
        for q in demo_queries:
            results = index.search(q, top_k=5)
            print_results(q, results, top_k=3)
            print()


if __name__ == "__main__":
    main()
