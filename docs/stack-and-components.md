# Project walkthrough & intended stack

**Status:** explanatory companion to the design package. This document summarizes
the existing docs; where it disagrees with them, they are authoritative.

**Scope:** what the system is, how a query and a corpus document flow through it,
and which packages each component is intended to use.

> **No code exists yet.** The repository contains documentation, the corpus
> manifest, and `.gitignore` — no `pyproject.toml`, no `package.json`, and no
> application code. The packages below are the intended stack, not installed
> dependencies.

**Companion documents:** [architecture.md](architecture.md) ·
[clinical-safety.md](clinical-safety.md) · [corpus-spec.md](corpus-spec.md) ·
[eval-plan.md](eval-plan.md) · [roadmap.md](roadmap.md) ·
[open-questions.md](open-questions.md) · [adr/](adr/)

**Package status legend:**

- ✅ **named in the design**
- ◐ **implied by a named choice** (you cannot use the named tool without it)
- ○ **not decided yet**

---

## 1. What the project is

A **clinical reference assistant for physical therapists treating stroke
patients**. The PT opens a **patient case** (complaints, history, vitals,
assessments), the system computes the recovery phase and risk flags, and then
the PT asks **focused questions about that open case** — "what dose of
task-specific gait training is supported in early subacute stroke?", "what's
the MCID for the Berg Balance Scale?", "does our protocol allow standing on
day 3 post-tPA?". The system retrieves the relevant passages from a curated,
licensed, versioned corpus, then produces a structured answer where **every
clinical claim carries a citation**.

It is deliberately **not**:

- a diagnostic system
- a prescribing or ordering system
- a patient-facing chatbot
- a general-purpose medical LLM
- something that gives individualized medical direction

The intended users are inpatient rehab PTs, outpatient neuro PTs, home-health
PTs, PT students under supervision, and a clinical curator who approves corpus
content.

The six jobs in v1 are:

1. **Intervention selection and dose** — task-specific practice, CIMT, gait
   training, BWS treadmill, FES, robotics, VR, strength, aerobic, dual-task.
2. **Outcome measures** — measure choice, psychometrics, MCID/MDC, cutoffs,
   administration notes.
3. **Prognosis and trajectory** — framed with uncertainty and time windows,
   never as a promise.
4. **Local protocol and precautions** — institution-specific overlays,
   contraindications, post-tPA/post-thrombectomy mobilization rules.
5. **Documentation / HEP drafting support** — evidence-linked phrasing the PT
   edits before use.
6. **Conflict surfacing** — where sources disagree, show both with year and
   grade rather than synthesizing a middle ground.

Explicitly out of scope for v1: diagnosis, medication/prescribing,
individualized medical orders, time-critical emergency triage, imaging
interpretation, EHR write-back, patient-facing use, billing/coding, pediatric
stroke, and non-English corpora.

The five non-negotiables baked into every layer:

1. **Citation or it didn't happen** — unsupported claims are stripped.
2. **No PHI** — patient context is a coarse, typed, dropdown-only struct; no
   identifiers, no free text.
3. **Abstain over guess** — "not in the corpus" is a valid, first-class answer.
4. **Eval-first** — the golden set and gates exist before the UI.
5. **Clinician owns the decision** — the tool informs, never orders.

---

## 2. The architecture, end to end

### Query path

```text
PT question + optional de-identified context
        │
        ▼
1. Guardrails (red flag / out of scope)
        │
        ▼
2. Query understanding (intent, entities, acronyms, filters, rewrites)
        │
        ▼
3. Hybrid retrieval
   ├── BM25 / Postgres FTS ── top 50
   └── dense pgvector ─────── top 50
        │
        ▼
4. Reciprocal rank fusion → top 20
        │
        ▼
5. Cross-encoder rerank → top 8
        │
        ▼
6. Parent-section expansion + dedupe → 6–8k token context
        │
        ▼
7. Schema-constrained generation (claims + citations + grades)
        │
        ▼
8. Grounding verifier (citation existence, entailment, numeric guard)
        │
        ▼
9. Confidence derivation + SSE response + redacted audit event
```

**Why each step exists:**

- **Guardrail first.** A red-flag question ("patient is more drowsy today, can
  we stand them?") must never receive therapy advice mixed with an emergency
  message. The guardrail returns escalation text and a local emergency contact,
  and the turn is logged separately.
- **Query understanding** handles the acronym-dense language (`CIMT`, `FES`,
  `BBS`, `10MWT`, `FAC`, `TUG`) with a deterministic synonym layer first, then a
  model for ambiguity. It also derives metadata filters so pediatric content and
  wrong-phase evidence do not leak in.
- **Hybrid retrieval** exists because dense embeddings blur exact acronyms and
  numbers, while lexical search misses paraphrase ("constraint-induced movement
  therapy" vs "CIMT" vs "forced use").
- **RRF + rerank** trades cheap recall for expensive precision: 100 candidates
  in, 8 passages out.
- **Parent expansion** means you retrieve a small chunk for precision but give
  the model the surrounding section, so a recommendation is not read out of
  context.
- **Abstention before generation:** if the best reranked score is below a
  per-intent floor, the system returns `insufficient_evidence` plus the nearest
  sources. It does not let the model "be helpful."
- **Generation is structured, not prose.** The model must emit a JSON object
  with `recommendations`, `citations`, `confidence`, `conflicts`, `abstained`,
  and `patient_context_used`. Malformed output gets one repair attempt, then a
  template-driven "sources only" fallback.
- **Verification is post-generation and fail-closed.** Every citation must exist
  in the retrieved set; every cited claim must be entailed by the cited span;
  every number must appear verbatim in a cited quote; contradictions with
  evidence grades or local policy are flagged. Unsupported claims are removed
  and confidence is recomputed from signals, not from the model's self-report.

### Corpus path

```text
fetch/upload → checksum/dedupe → parse → normalize → section-aware chunking
→ recommendation extraction → tag → embed → curator review → atomic publish
```

Key invariants:

- A document version is **immutable**; corrections create a new version.
- Publishing is **atomic** and gets a `corpus_version` label. Every answer
  records the version, prompt version, and model used, so a citation can be
  reproduced later.
- Chunking never splits a recommendation, a table row, or a numbered list item —
  those are the most common grounding failures.
- Recommendations are extracted as structured atoms (`statement`,
  `grade_system`, `class_of_recommendation`, `level_of_evidence`, `quote`,
  `chunk_id`) with a verbatim quote hash. An LLM proposes; a human curator
  approves.
- Outcome measures (BBS, 10MWT, 6MWT, TUG, FAC, FMA-UE, ARAT, Barthel, mRS,
  NIHSS) are **structured cards**, not retrieved prose, because MCID/MDC numbers
  are the highest-risk confabulation surface. The model may cite them but not
  recompute them.
- Superseded guidelines are demoted and labelled, not silently deleted.

### Data model

Postgres tables: `users`, `sites`, `source_documents`, `document_versions`,
`sections`, `chunks` (text, embedding, `tsvector`, tags, page range),
`recommendations`, `outcome_measures`, `corpus_versions`, `audit_events`,
`feedback`, `eval_datasets`, `eval_cases`, `eval_runs`.

The important design detail: chunks carry both the vector and the lexical index
in the same row, along with inherited metadata (org, year, tier, phase, domain,
intervention, population, scope). That makes filtered hybrid search a single SQL
query instead of a join across two systems.

### API surface

`POST /v1/chat` (SSE), `POST /v1/retrieve`, `GET /v1/corpus/sources`,
`GET /v1/corpus/sources/{id}`, `GET /v1/corpus/versions`,
`POST /v1/corpus/publish`, `GET /v1/outcomes`, `POST /v1/feedback`,
`POST /v1/eval/run`, `GET /v1/admin/health`, `GET /v1/admin/audit`.

Every refusal is machine-readable: `red_flag_escalation`, `out_of_scope`,
`insufficient_evidence`, `needs_local_protocol`, `conflicting_evidence`,
`degraded_retrieval`, `provider_unavailable`, `validation_error`.

### Evaluation

The eval set is the specification. Target 150 golden items across 11 strata
(intervention/dose, outcome measures, prognosis, local protocol, safety,
out-of-corpus, conflicts, acronym robustness, prompt injection, adversarial
individualization, multi-turn). Separate retrieval-only set of 300–500 queries
with gold labels, and a safety set that is a release blocker.

Gates: recall@10 ≥ 0.85, citation precision ≥ 0.95, groundedness ≥ 0.90, zero
red-flag failures, schema validity ≥ 99.5%, abstention precision/recall ≥ 0.90.

CI runs lint/type/unit on every PR, retrieval smoke on retrieval changes, a
40-case eval-smoke on prompt/RAG/corpus changes, and the full 150-case suite
nightly.

### Deployment

Three topologies:

| Topology | Use | Stack |
|---|---|---|
| **A. Local dev** | Contributors, eval iteration | SQLite + JSON/numpy vectors, no Docker required |
| **B. Clinic-hosted** | Sites that forbid external egress | docker-compose: API + web + Postgres/pgvector + Ollama + local reranker |
| **C. Managed cloud** | Multi-site pilot | Kubernetes/ECS, managed Postgres, object store, hosted LLM under BAA |

The provider adapter layer is what makes B and C a config choice rather than a
fork.

---

## 3. Component-by-component packages

### Backend / API

| Component | Job | Package / tool | Status |
|---|---|---|---|
| HTTP API | REST endpoints, SSE streaming | **FastAPI** | ✅ |
| Data contracts | Validate API bodies and LLM output with the same models | **Pydantic v2** | ✅ |
| Settings | Typed environment config, feature flags, thresholds | **pydantic-settings** | ◐ |
| ASGI server | Run the app | **Uvicorn** | ◐ |
| SSE responses | Stream `meta`, `retrieval`, `token`, `answer`, `done`, `error` | **sse-starlette** | ◐ |
| ORM | Models, repositories, transactions | Supabase client (`supabase-py`) + raw SQL; SQLAlchemy removed | ◐ |
| Migrations | Schema evolution, corpus version tables | Supabase CLI (`supabase migration new`, `supabase db push`); Alembic removed | ◐ |
| Postgres driver | Async DB access | **psycopg 3** or **asyncpg** | ◐ |
| Vector types | `Vector(1024)` column support | **pgvector** Python adapter | ◐ |
| HTTP client | Provider calls, web fetches | **httpx** | ◐ |
| Auth / RBAC | `viewer < clinician < curator < admin`; local accounts first | Supabase Auth (GoTrue) + `profiles` table | ✅ |
| Object storage | Raw PDFs, parsed artifacts | Supabase Storage (private buckets, signed URLs) | ✅ |
| PHI redaction | Strip identifier-shaped text before logging/provider calls | **not chosen** — candidate: Presidio | ○ |
| Tracing | One trace per query, retrieval spans, model calls | **OpenTelemetry SDK + FastAPI instrumentation** | ✅ |
| Metrics | Latency, abstention rate, provider errors | **prometheus-client** + Supabase built-in metrics | ◐ |
| Logging | Structured JSON logs with redaction filter | **stdlib logging** or **structlog** | ○ |
| CLI | `ingest.py`, `publish.py`, `eval.py` | **Typer** or stdlib `argparse` | ○ |

### RAG pipeline

| Component | Job | Package / tool | Status |
|---|---|---|---|
| Guardrail classifier | Red-flag categories + scope refusal | Rules + LLM/small classifier; **no package chosen** | ○ |
| Query understanding | Intent, PICO entities, acronym expansion, filters, rewrites | Custom rules + YAML synonym map; **PyYAML**; optional **spaCy** | ◐ |
| Lexical retrieval | BM25-style ranking over chunks | **Postgres `tsvector` + GIN** (built-in); **SQLite FTS5** for dev | ✅ |
| Dense retrieval | Cosine similarity over embeddings | **pgvector**; **numpy** for SQLite dev | ✅ |
| Fusion | Reciprocal rank fusion, k=60 | Custom Python (stdlib) | ✅ |
| Reranker | Cross-encoder top-8 precision | **bge-reranker-v2-m3** via **sentence-transformers CrossEncoder** or **FlagEmbedding**; **Cohere Rerank** as hosted alternative | ✅ |
| Embeddings | 1024-dim document/query vectors | **OpenAI SDK** for `text-embedding-3-large`; **sentence-transformers** or **FlagEmbedding** for `bge-m3` / `bge-base-en-v1.5` | ✅ |
| Token counting | Enforce 350–650 token chunks and 6–8k context budget | **tiktoken** (OpenAI) / **tokenizers** (HF) | ◐ |
| Generation | Schema-constrained answer JSON + streaming | **openai**, **anthropic**, **ollama** SDKs behind a `Protocol` | ✅ |
| Structured output enforcement | Force valid JSON schema | Provider JSON-schema mode; for local models **outlines** or **vLLM guided decoding** | ○ |
| Grounding verifier | Claim ↔ cited span entailment | LLM judge via provider; optional **transformers** NLI model | ◐ |
| Numeric guard | Reject MCID/MDC/dose numbers absent from cited quotes | Custom Python | ✅ |
| Confidence derivation | Combine rerank score, source count, agreement, verifier pass rate | Custom Python | ✅ |
| Prompt loading | Versioned prompts by key | Files + optional **Jinja2** | ◐ |

### Ingestion

| Component | Job | Package / tool | Status |
|---|---|---|---|
| PDF text extraction | Text layer first | **PyMuPDF** | ✅ |
| PDF structure / tables | Reading order, headings, table preservation | **docling** | ✅ |
| OCR fallback | Scanned pages / low text yield | **OCRmyPDF** + **Tesseract** | ✅ |
| HTML ingestion | NICE NG236 and CSBPR are better as HTML | **not chosen** — candidates: **selectolax**, **BeautifulSoup + lxml**, **trafilatura** | ○ |
| Normalization | Headers/footers, ligatures, hyphenation | Custom + `unicodedata` / `re` | ✅ |
| Chunking | Section-aware, 350–650 tokens, 10–15% overlap | Custom Python | ✅ |
| Recommendation extraction | LLM proposes atoms; curator approves | LLM provider + curator UI | ✅ |
| Tagging | Closed enums for phase, domain, intervention, population | Custom Python enums | ✅ |
| Manifest / checksums | Source registry, idempotent ingest | **PyYAML** (or **ruamel.yaml** for round-trip writes) + **hashlib** | ◐ |
| Publishing | Atomic corpus version bump | Custom CLI + SQLAlchemy | ✅ |

### Data and infrastructure

| Component | Job | Package / tool | Status |
|---|---|---|---|
| Primary database | Relational + FTS + vectors in one place | Supabase Postgres 16 + pgvector (managed) | ✅ |
| Vector index | ANN search | **pgvector** (HNSW/IVFFlat; exact scan is fine at 30k chunks) | ✅ |
| Development database | No-Docker local dev and tests | Supabase CLI local stack (Docker) | ◐ |
| Object store | Raw PDFs, parsed artifacts | Supabase Storage (private buckets, signed URLs) | ✅ |
| Cache | Embedding cache, answer cache, eval result cache | **not chosen** — in-process (`cachetools`), Postgres, or Redis | ○ |
| Packaging | Single-command local/clinic deploy | **Docker** + **docker-compose** | ✅ |
| Local model runtime | Clinic-hosted generation | **Ollama** or **vLLM** | ✅ |
| Observability | Traces, metrics, dashboards | **OpenTelemetry** → **Prometheus** / **Grafana**; JSONL trace store | ✅ |
| CI | Lint, types, unit, eval smoke | **GitHub Actions**, **ruff**, **mypy**, **eslint** | ✅ |

### Frontend

| Component | Job | Package / tool | Status |
|---|---|---|---|
| UI framework | Ask view, answer view, source drawer, curator console | **React 18** | ✅ |
| Build tool | Dev server and production build | **Vite** | ✅ |
| Language | Type safety | **TypeScript** | ✅ |
| Styling | Utility CSS | **Tailwind** | ✅ |
| Server state | Fetching, caching, invalidation | **TanStack Query** | ✅ |
| Client validation | Mirror API contracts | **zod** | ✅ |
| Routing | Pages and role-gated routes | **not chosen** — React Router is the default candidate | ○ |
| SSE client | `POST /chat` streaming | Native `EventSource` only supports GET, so use **`fetch` + ReadableStream** or **`@microsoft/fetch-event-source`** | ◐ |
| Markdown rendering | Render `answer_markdown` safely | **react-markdown** + **rehype-sanitize** (retrieved text is untrusted; never `dangerouslySetInnerHTML`) | ○ |
| PDF/source viewer | Show exact section/page | **pdfjs-dist** or **react-pdf** | ○ |
| Component primitives | Accessible dropdowns/dialogs | **Radix UI** or **Headless UI** | ○ |
| Frontend tests | Unit + end-to-end | **Vitest**, **Testing Library**, **Playwright** | ○ |
| Accessibility | WCAG AA checks | **axe-core** | ✅ |

### Evaluation

| Component | Job | Package / tool | Status |
|---|---|---|---|
| Test runner | Unit, integration, eval smoke | **pytest** | ✅ |
| Async/API tests | Exercise FastAPI endpoints | **pytest-asyncio** + **httpx** | ◐ |
| Golden-file contracts | Freeze answer schema output | **syrupy** or custom JSON fixtures | ○ |
| Semantic metrics | Groundedness, context precision | **Ragas** | ✅ |
| Judge | Claim entailment and rubric scoring | LLM provider (different model family from generator) | ✅ |
| Deterministic metrics | Required/forbidden facts, citation existence, schema validity | Custom Python | ✅ |
| Reports | Per-run metrics, regressions, failing case IDs | Custom Markdown/JSON | ○ |

---

## 4. Important technical caveats

These are the places where the docs name a tool but the package-level reality
needs a decision before coding:

1. **"BM25 / Postgres FTS" is not actually BM25.** Vanilla Postgres full-text
   search ranks with `ts_rank_cd`, not BM25. If you want true BM25 you need
   **ParadeDB `pg_search`**, a Python implementation like **`bm25s`**, or you
   accept Postgres ranking and stop calling it BM25. This changes recall
   numbers, so decide before the retrieval spike.

2. **`docling` is heavy.** It pulls layout models and significant dependencies,
   and offline clinic installs need those model artifacts bundled. A leaner
   start is PyMuPDF plus custom heading detection; add docling only if section
   structure actually fails on the AHA/NICE documents.

3. **`bge-reranker-v2-m3` on CPU may not hit 100–300 ms.** That budget likely
   assumes a GPU. Benchmark on the target clinic hardware; otherwise use a
   smaller reranker or hosted Cohere.

4. **Local 8B models often do not enforce JSON schema.** The answer contract
   depends on structured output. For Ollama/vLLM you may need **outlines** or
   vLLM's guided JSON decoding, not just a prompt that says "return JSON."

5. **`Ragas` is an eval-only dependency and it is heavy** (it brings a
   LangChain stack). Keep it in an optional `[eval]` extra so the runtime image
   stays small and auditable.

6. **SSE over POST breaks native `EventSource`.** Plan for `fetch` streaming on
   the client. This is a small thing that surprises people late.

7. **Markdown from retrieved PDFs is untrusted input.** Sanitize it on render;
   this is both an XSS issue and part of the prompt-injection story.

8. **The design is framework-light on purpose.** There is no LangChain or
   LlamaIndex orchestration layer in the spec; the pipeline is explicit modules
   with typed boundaries. That is good for auditability and latency, and it
   means you own the orchestration code.

9. **Supabase RLS is defense-in-depth, not a substitute for app-level auth.**
   A leaked service-role key bypasses all policies. The service-role key must
   never reach the browser, must be rotated on a schedule, and RLS policies
   need `pgTAP` tests in CI. Self-hosted Supabase (clinic-hosted topology) is
   a heavy stack (Kong, GoTrue, PostgREST, Storage, Realtime, Studio,
   imgproxy) — validate it in a Phase 1 spike before promising no-egress
   deployment.

---

## 5. What is genuinely undecided

The docs leave these dependency choices open, and they block a real
`pyproject.toml` / `package.json`:

- **Auth:** decided — Supabase Auth (GoTrue) + `profiles` table; SSO adapter
  (Entra ID / Okta) is the open question Q2.
- **PHI redaction:** required by the safety case, but no library is named.
  Presidio is the obvious candidate; regex-first is cheaper.
- **Object store:** decided — Supabase Storage (private buckets, signed URLs).
- **HTML ingestion:** NICE and CSBPR are HTML sources; only PDF parsing is
  specified.
- **Cache:** embedding cache, answer cache, eval result cache — technology not
  chosen.
- **Judge model and NLI vs LLM verifier:** the design allows either; the choice
  affects cost and latency.
- **Frontend routing, markdown, PDF viewer, and test stack:** all unspecified.
- **Secrets management and cloud hosting details:** deliberately
  deployment-specific.

---

## Appendix — minimum Phase 0 dependency set (proposed)

Not yet committed to the repo; this is the smallest set implied by the design.

**Runtime:**

`fastapi`, `uvicorn[standard]`, `pydantic`, `pydantic-settings`,
`supabase-py`, `psycopg[binary]`, `pgvector`, `httpx`, `PyYAML`, `numpy`,
`PyMuPDF`, `sse-starlette`, `python-multipart`, `opentelemetry-api`,
`opentelemetry-sdk`, `opentelemetry-instrumentation-fastapi`,
`prometheus-client`

**Development:**

`pytest`, `pytest-asyncio`, `httpx`, `ruff`, `mypy`, `respx`

**Optional / deferred:**

`openai`, `anthropic`, `cohere`, `sentence-transformers`, `FlagEmbedding`,
`docling`, `ocrmypdf`, `ragas`, `presidio-analyzer`, `presidio-anonymizer`,
`selectolax`
