# ADR 0002 — Provider adapters for LLM, embeddings and reranker

**Status:** Accepted · 2026-11-22
**Related:** [architecture.md §7.1](../architecture.md)

## Context

Some clinical sites forbid external network egress for anything touched by
patient context; others are fine with a BAA-covered cloud provider. Model
availability and pricing change every quarter. Locking the pipeline to one SDK
would force a fork per deployment and make evaluation non-comparable.

## Decision

Define `LLMProvider`, `EmbeddingProvider`, `Reranker` protocols in
`app/providers/` and implement adapters: OpenAI, Azure OpenAI, Ollama, vLLM, and
local `sentence-transformers`/`bge` models. The pipeline depends only on the
protocols; adapters are selected by config and declare capabilities (context
window, JSON-schema support, zero-retention support).

## Consequences

- Positive: clinic-hosted and cloud deployments share one codebase; tests run
  against a fake adapter; model swaps are eval-compared, not blind.
- Negative: lowest-common-denominator features — no reliance on provider-specific
  tool-calling or caching; some adapter code is pure translation.
- Constraint: the answer schema must be enforced *by the server*, not by a
  provider's JSON mode, because not all adapters support it.

## Alternatives rejected

- **Direct SDK calls:** fast to start, hostile to on-prem sites.
- **LangChain/LlamaIndex as the abstraction:** useful prototypes, but it owns the
  prompt/retrieval loop and hides exactly the details we need to audit.