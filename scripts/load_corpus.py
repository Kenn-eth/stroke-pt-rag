#!/usr/bin/env python3
"""Load parsed corpus into Supabase.

Reads corpus/parsed/*.json and corpus/manifests/sources.yaml,
then inserts into: corpus_versions, source_documents, document_versions,
sections, chunks.

Uses the service_role key (bypasses RLS) for admin writes.

Usage:
    python scripts/load_corpus.py
    python scripts/load_corpus.py --version v0.1
    python scripts/load_corpus.py --dry-run
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from uuid import uuid4

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "api"))

PARSED_DIR = ROOT / "corpus" / "parsed"
MANIFEST_PATH = ROOT / "corpus" / "manifests" / "sources.yaml"


def load_manifest() -> dict[str, dict]:
    with open(MANIFEST_PATH, encoding="utf-8") as f:
        sources = yaml.safe_load(f)
    return {s["id"]: s for s in sources}


def load_parsed_files() -> list[dict]:
    files = sorted(PARSED_DIR.glob("*.json"))
    if not files:
        print(f"No parsed JSON files in {PARSED_DIR}")
        sys.exit(1)
    docs = []
    for f in files:
        with open(f, encoding="utf-8") as fh:
            docs.append(json.load(fh))
    return docs


def build_rows(manifest: dict[str, dict], parsed_docs: list[dict], version_label: str):
    corpus_version_id = str(uuid4())

    source_doc_rows = []
    doc_version_rows = []
    section_rows = []
    chunk_rows = []

    for doc in parsed_docs:
        sid = doc["source_id"]
        meta = manifest.get(sid)
        if not meta:
            print(f"  SKIP {sid}: not in manifest")
            continue

        source_doc_id = str(uuid4())
        doc_version_id = str(uuid4())

        source_doc_rows.append({
            "id": source_doc_id,
            "org": meta["organization"],
            "title": meta["title"],
            "doc_type": meta["doc_type"],
            "year": meta.get("year"),
            "doi_url": meta.get("doi_or_url"),
            "license": meta["license"],
            "permitted_use": meta["permitted_use"],
            "tier": meta["tier"],
            "checksum": meta.get("checksum", ""),
            "status": "parsed",
        })

        doc_version_rows.append({
            "id": doc_version_id,
            "source_document_id": source_doc_id,
            "version_label": version_label,
            "file_ref": meta.get("file", ""),
            "page_count": doc.get("page_count"),
            "parser_version": "pymupdf-chunker-v1",
        })

        section_id_map: dict[str, str] = {}
        for sec in doc["sections"]:
            sec_id = str(uuid4())
            section_id_map[sec["section_path"]] = sec_id
            section_rows.append({
                "id": sec_id,
                "document_version_id": doc_version_id,
                "parent_id": None,
                "section_path": sec["section_path"],
                "heading": sec["heading"],
                "ordinal": sec["ordinal"],
            })

        for chunk in doc["chunks"]:
            sec_id = section_id_map.get(chunk["section_path"])
            tags = {}
            if chunk.get("is_recommendation"):
                tags["is_recommendation"] = True
            chunk_rows.append({
                "id": str(uuid4()),
                "document_version_id": doc_version_id,
                "section_id": sec_id,
                "ordinal": chunk["ordinal"],
                "text": chunk["text"],
                "token_count": chunk["token_count"],
                "page_from": chunk.get("page_from"),
                "page_to": chunk.get("page_to"),
                "chunk_hash": chunk["chunk_hash"],
                "embedding": None,
                "corpus_version": version_label,
                "tags": json.dumps(tags),
            })

    corpus_version_row = {
        "id": corpus_version_id,
        "label": version_label,
        "notes": f"Initial load: {len(source_doc_rows)} sources, {len(chunk_rows)} chunks",
        "is_active": True,
    }

    return corpus_version_row, source_doc_rows, doc_version_rows, section_rows, chunk_rows


def insert_to_supabase(corpus_version_row, source_doc_rows, doc_version_rows, section_rows, chunk_rows):
    import os
    from supabase import create_client

    url = os.environ.get("SUPABASE_URL", "http://127.0.0.1:54351")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not key:
        from dotenv import load_dotenv
        load_dotenv(ROOT / ".env")
        key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not key:
        print("ERROR: SUPABASE_SERVICE_ROLE_KEY not set")
        sys.exit(1)

    client = create_client(url, key)

    print(f"  Inserting corpus_version: {corpus_version_row['label']}")
    client.table("corpus_versions").insert(corpus_version_row).execute()

    print(f"  Inserting {len(source_doc_rows)} source_documents...")
    for row in source_doc_rows:
        client.table("source_documents").insert(row).execute()

    print(f"  Inserting {len(doc_version_rows)} document_versions...")
    for row in doc_version_rows:
        client.table("document_versions").insert(row).execute()

    print(f"  Inserting {len(section_rows)} sections...")
    for row in section_rows:
        client.table("sections").insert(row).execute()

    print(f"  Inserting {len(chunk_rows)} chunks...")
    batch_size = 50
    for i in range(0, len(chunk_rows), batch_size):
        batch = chunk_rows[i:i + batch_size]
        client.table("chunks").insert(batch).execute()
        done = min(i + batch_size, len(chunk_rows))
        print(f"    {done}/{len(chunk_rows)}")

    print("  Done!")


def main():
    parser = argparse.ArgumentParser(description="Load parsed corpus into Supabase")
    parser.add_argument("--version", default="v0.1", help="Corpus version label")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be inserted")
    args = parser.parse_args()

    print("Loading manifest and parsed files...")
    manifest = load_manifest()
    parsed_docs = load_parsed_files()
    print(f"  Manifest: {len(manifest)} sources")
    print(f"  Parsed: {len(parsed_docs)} documents")

    corpus_version_row, source_doc_rows, doc_version_rows, section_rows, chunk_rows = build_rows(
        manifest, parsed_docs, args.version
    )

    print(f"\nCorpus version: {args.version}")
    print(f"  Sources:  {len(source_doc_rows)}")
    print(f"  Versions: {len(doc_version_rows)}")
    print(f"  Sections: {len(section_rows)}")
    print(f"  Chunks:   {len(chunk_rows)}")
    total_tokens = sum(c["token_count"] for c in chunk_rows)
    print(f"  Tokens:   {total_tokens:,}")

    if args.dry_run:
        print("\nDry run — nothing inserted.")
        return

    print("\nInserting into Supabase...")
    insert_to_supabase(corpus_version_row, source_doc_rows, doc_version_rows, section_rows, chunk_rows)

    print(f"\nCorpus version '{args.version}' loaded and set as active.")


if __name__ == "__main__":
    main()
