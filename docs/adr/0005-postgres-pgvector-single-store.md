# ADR 0005 — Single Postgres store with pgvector for v1

**Status:** Accepted · 2026-11-22
**Related:** [architecture.md §5, §7](../architecture.md)

## Context

The v1 corpus is small (≤ 60 documents, ≤ 30k chunks) and the workload is
read-heavy with tight latency targets. Retrieval needs lexical search, vector
search, and structured metadata filters over the same records. Operating a
separate vector database adds deployment complexity for clinic-hosted installs
and creates consistency problems between metadata and vectors.

## Decision

Use one Postgres 16 instance with `pgvector` for embeddings and `tsvector`/GIN
for BM25-style lexical search. All chunks carry metadata columns and tags in the
same row. Local development uses SQLite with JSON vectors and in-memory cosine
search behind the same repository interface.

## Consequences

- Positive: one backup/restore story, transactional publish, filters and vectors
  in one query, easy clinic packaging.
- Negative: HNSW tuning and index maintenance are our problem; very large corpora
  (> 1M chunks) would need a dedicated store.
- Follow-up: benchmark HNSW (`m`, `ef_search`) on the eval set; keep the
  repository interface clean so a swap stays possible.

## Alternatives rejected

- **Dedicated vector DB (Pinecone/Weaviate/Qdrant):** operational overhead and
  vendor risk outweigh benefits at this scale.
- **In-process FAISS only:** loses transactional metadata filtering and
  multi-replica consistency.