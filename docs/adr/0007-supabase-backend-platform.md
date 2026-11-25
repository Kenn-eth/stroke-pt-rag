# ADR-0007 — Supabase as the backend platform

**Status:** Accepted · 2026-11-25
**Relates to:** ADR-0002 (provider adapters), ADR-0005 (single Postgres store)
**Supersedes:** the self-managed data, auth, and object-storage assumptions in
architecture v0.1

---

## Context

The v0.1 design assumed the team would build and operate the entire backend:
FastAPI with SQLAlchemy and Alembic, a custom user/role model, custom session
handling, and an object store for raw documents. That is a large operational
surface for a small team, and none of it differentiates the product.

The team has decided to use **Supabase** as the backend platform. Supabase
provides managed Postgres (with `pgvector`), authentication (GoTrue), object
storage, row-level security (RLS), PostgREST, Edge Functions, backups, and
observability. The clinical value of this project lives in the curated corpus and
the RAG pipeline, not in re-implementing auth or file storage.

The RAG pipeline still needs Python: PDF structure extraction (`docling`),
OCR (`OCRmyPDF`/Tesseract), local embeddings, cross-encoder reranking, NLI/judge
verification, and batch ingestion. Those do not fit comfortably in Deno Edge
Functions or in database triggers.

## Decision

1. **Supabase is the system of record and platform layer**: Postgres 16 +
   `pgvector`, Auth, Storage, and RLS. It replaces the self-managed database,
   auth service, and object store.
2. **A Python RAG engine remains the only place clinical pipeline logic lives.**
   It exposes the `/v1` API (`/chat`, `/retrieve`, `/corpus`, `/outcomes`,
   `/feedback`, `/eval`, `/admin`), verifies Supabase access tokens, and runs
   ingestion.
3. **Supabase Edge Functions are limited to platform hooks** — custom access
   token claims and storage/ingestion webhooks. They do not orchestrate RAG,
   call the LLM, or contain guardrail logic in v1.
4. **Schema is SQL-first and owned by Supabase CLI migrations.** Alembic is not
   used. The RAG engine uses `supabase-py` for platform operations and
   `asyncpg`/`psycopg` for bulk ingestion and complex SQL; SQLAlchemy is optional
   and not part of the v1 contract.
5. **Hybrid retrieval runs in Postgres** through a `security invoker` RPC
   (`hybrid_search`): Postgres full-text search plus `pgvector`, fused with
   reciprocal rank fusion and filtered by site/tags. Cross-encoder reranking and
   parent expansion stay in Python.
6. **RLS is enforced for every clinician-facing read.** The RAG engine creates a
   request-scoped Supabase client using the caller's JWT. The service-role key
   is used only for ingestion, publishing, evaluation, and admin operations, and
   never reaches the browser.
7. **Roles and site membership live in `app_metadata`** (trusted claims set by a
   custom access token hook) backed by `profiles` and `user_roles` tables. The
   database is the source of truth; claims are a cache.
8. **Documents live in private Storage buckets.** The RAG engine issues
   short-lived signed URLs after an authorization check. Bucket policies deny
   direct clinician access to raw files.
9. **Hosted Supabase is the default.** Clinic sites that forbid external egress
   require either a self-hosted Supabase deployment or a private-region hosted
   deployment, validated by a Phase 1 spike.

## Consequences

**Positive**

- Removes custom auth, session, password, storage, and backup work.
- One Postgres for relational data, FTS, vectors, RLS, and audit.
- RLS gives defense-in-depth for multi-site isolation.
- Managed backups/PITR, connection pooling, and observability come with the
  platform.
- Faster path to a working vertical slice.

**Negative / risks**

- Vendor dependency for auth, storage, and database availability.
- A BAA/DPA is required for hosted production use, even though the design avoids
  PHI; confirm plan eligibility and data region.
- Self-hosted Supabase is a substantial stack (Kong, GoTrue, PostgREST, Storage,
  Realtime, Studio, imgproxy), so "clinic-hosted with no egress" is not free.
- Local development now needs Docker for the Supabase CLI stack (or a hosted dev
  project).
- RLS mistakes and service-role leakage are high-impact; both need tests and
  secret discipline.
- Supabase's pooler in transaction mode has prepared-statement constraints;
  bulk ingestion should use a direct connection.
- Edge Functions have wall-clock and memory limits and are unsuitable for
  ingestion.

**Mitigations**

- Separate Supabase projects for dev/staging/prod; no shared keys.
- `pgTAP` tests for RLS in CI; policy review is a required migration check.
- Service-role key stored in the RAG engine's secret manager, rotated on a
  schedule, never in the frontend bundle.
- Prefer direct connections for migrations and ingestion; use the pooler for
  request-scoped API traffic.
- Phase 1 spike benchmarks self-hosted Supabase before promising no-egress
  clinic deployment.
- Contract tests pin the Supabase client and SQL RPC surface so the platform can
  be replaced if needed.

## Alternatives considered

| Alternative | Why not |
| --- | --- |
| **Pure Supabase**: PostgREST + Edge Functions for chat/retrieval, no Python service | Ingestion (docling/OCR/embeddings) and the eval harness are Python; duplicating guardrail and verification logic in Deno/TS is a maintenance and safety hazard |
| **Supabase only for Postgres**, keep custom auth/storage | Leaves the most undifferentiated operational work in place; no RLS-based defense-in-depth |
| **Managed Postgres + Auth0 + S3** | More vendors, more glue, more contracts to secure |
| **Keep SQLite for dev** | Diverges from production RLS, extensions, and SQL behavior; Supabase local stack is the honest dev target |
| **Self-managed Postgres only** | Rejected in ADR-0005; one managed store is simpler |

## Follow-up decisions

- Hosted vs self-hosted Supabase for the first pilot site (open question Q1).
- Whether to use Supabase's SAML SSO or an external IdP for the pilot (Q2).
- Supabase plan/BAA/region and backup retention.
- Whether the frontend may call PostgREST directly for any non-sensitive reads;
  default is no.
