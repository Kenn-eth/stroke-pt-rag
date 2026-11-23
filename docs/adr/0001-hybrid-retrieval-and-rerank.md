# ADR 0001 — Hybrid retrieval with fusion and cross-encoder rerank

**Status:** Accepted · 2026-11-22
**Deciders:** Engineering, clinical curator
**Related:** [architecture.md §3.3](../architecture.md)

## Context

Stroke-rehabilitation queries mix exact tokens that must match literally
(`10MWT`, `BBS 45`, `COR IIa`, `LOE B-R`, `tPA 24 h`) with natural-language
paraphrase ("walking practice after stroke", "forced use of the weak arm").
Dense embeddings handle paraphrase but blur acronyms and numbers; BM25 nails the
tokens but misses paraphrase. Clinical tables contain numeric thresholds that
must be retrieved exactly.

## Decision

Run BM25 (Postgres full-text) and dense vector search (pgvector) in parallel over
the same filtered chunk set, fuse with reciprocal rank fusion (k=60), rerank the
top 20 with a cross-encoder (`bge-reranker-v2-m3` local, Cohere optional), then
expand the top 8 to their parent sections.

## Consequences

- Positive: recall and top-k precision both improve; acronym and number queries
  stop failing; single Postgres store keeps ops simple.
- Negative: two indexes to maintain, extra latency (~100–300 ms for rerank), and
  fusion weights become a tuning surface that must be eval-gated.
- Follow-up: if rerank latency exceeds budget on clinic hardware, degrade to RRF
  order and flag `degraded_rerank`.

## Alternatives rejected

- **Dense only:** fails numeric/acronym queries in evaluation.
- **BM25 only:** misses paraphrase and synonymy; unacceptable for clinicians.
- **Managed vector DB:** adds a vendor and a second consistency domain for a
  30k-chunk corpus.