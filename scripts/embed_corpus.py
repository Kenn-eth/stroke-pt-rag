#!/usr/bin/env python3
"""Generate embeddings for corpus chunks and write to Supabase.

Uses BAAI/bge-base-en-v1.5 (768 dimensions, local, free).
Downloads the model (~440 MB) on first run.

Usage:
    python scripts/embed_corpus.py
    python scripts/embed_corpus.py --batch-size 32
    python scripts/embed_corpus.py --dry-run
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "apps" / "api"))

MODEL_NAME = "BAAI/bge-base-en-v1.5"
DIMENSIONS = 768
INSTRUCTION_PREFIX = "Represent this document for retrieval: "


def get_supabase_client():
    from dotenv import load_dotenv
    from supabase import create_client

    load_dotenv(ROOT / ".env")
    url = os.environ.get("SUPABASE_URL", "http://127.0.0.1:54351")
    key = os.environ.get("SUPABASE_SERVICE_ROLE_KEY")
    if not key:
        print("ERROR: SUPABASE_SERVICE_ROLE_KEY not set")
        sys.exit(1)
    return create_client(url, key)


def fetch_chunks_without_embeddings(client) -> list[dict]:
    rows = []
    offset = 0
    page_size = 1000
    while True:
        resp = (
            client.table("chunks")
            .select("id, text")
            .is_("embedding", "null")
            .range(offset, offset + page_size - 1)
            .execute()
        )
        rows.extend(resp.data)
        if len(resp.data) < page_size:
            break
        offset += page_size
    return rows


def load_model():
    from sentence_transformers import SentenceTransformer

    print(f"Loading model {MODEL_NAME}...")
    t0 = time.time()
    model = SentenceTransformer(MODEL_NAME)
    print(f"  Model loaded in {time.time() - t0:.1f}s")
    dim = model.get_sentence_embedding_dimension()
    if dim != DIMENSIONS:
        print(f"  WARNING: model outputs {dim} dimensions, schema expects {DIMENSIONS}")
    return model


def embed_and_update(client, model, chunks: list[dict], batch_size: int, dry_run: bool):
    total = len(chunks)
    print(f"\nEmbedding {total} chunks (batch_size={batch_size})...")

    t0 = time.time()
    processed = 0

    for i in range(0, total, batch_size):
        batch = chunks[i:i + batch_size]
        texts = [INSTRUCTION_PREFIX + c["text"] for c in batch]

        embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)

        if not dry_run:
            for chunk, emb in zip(batch, embeddings):
                vec = emb.tolist()
                client.table("chunks").update({"embedding": vec}).eq("id", chunk["id"]).execute()

        processed += len(batch)
        elapsed = time.time() - t0
        rate = processed / elapsed
        eta = (total - processed) / rate if rate > 0 else 0
        print(f"  {processed}/{total}  ({rate:.1f} chunks/s, ETA {eta:.0f}s)")

    elapsed = time.time() - t0
    print(f"\nDone. {total} chunks in {elapsed:.1f}s ({total/elapsed:.1f} chunks/s)")


def main():
    parser = argparse.ArgumentParser(description="Generate embeddings for corpus chunks")
    parser.add_argument("--batch-size", type=int, default=16, help="Encoding batch size")
    parser.add_argument("--dry-run", action="store_true", help="Compute embeddings but don't write to DB")
    args = parser.parse_args()

    client = get_supabase_client()

    print("Fetching chunks without embeddings...")
    chunks = fetch_chunks_without_embeddings(client)
    print(f"  Found {len(chunks)} chunks to embed")

    if not chunks:
        print("All chunks already have embeddings.")
        return

    model = load_model()
    embed_and_update(client, model, chunks, args.batch_size, args.dry_run)

    if not args.dry_run:
        with_emb = client.table("chunks").select("id", count="exact").not_.is_("embedding", "null").execute()
        print(f"\nChunks with embeddings: {with_emb.count}")


if __name__ == "__main__":
    main()
