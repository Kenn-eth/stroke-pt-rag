# Architecture — Stroke Rehabilitation Assistant

**Status:** Draft v0.2 — Supabase backend revision (2026-11-25)
**Scope of this document:** everything needed to start implementation and to
argue about trade-offs concretely.
**Companion docs:** [clinical-safety.md](clinical-safety.md) ·
[corpus-spec.md](corpus-spec.md) · [eval-plan.md](eval-plan.md) ·
[roadmap.md](roadmap.md) · [open-questions.md](open-questions.md) ·
[supabase-platform.md](supabase-platform.md) ·
[ADR-0007](adr/0007-supabase-backend-platform.md)

---

## 0. TL;DR

A clinician-facing **Stroke Rehabilitation Assistant** — think of a super
knowledgeable junior colleague who can read the guidelines, compute recovery
phase and risk flags, draft plans, and answer focused questions about an open
patient case, but always refers to a senior PT (the human clinician) for the
final judgement and input. The PT opens a **patient case** (complaints, history,
vitals, assessments, home environment), the system computes the recovery phase
and risk flags, and then the PT asks **focused questions about that open case**
("what dose of task-specific gait training is supported in early subacute
stroke?", "MCID for the Berg Balance Scale in chronic stroke?", "does our
protocol allow standing after a hemorrhagic stroke on day 3?"). The system:

1. manages the case (intake, assessments, computed phase and risk flags),
2. understands the question in the context of the open case (intent, population,
   intervention, outcome, phase),
3. retrieves from a curated guideline/CPG/SR corpus using **hybrid lexical +
   dense search** with metadata filters,
4. reranks and expands to parent sections,
5. generates a **schema-constrained draft answer** with evidence grades and
   claim-level citations — presented for PT review, not issued as an order,
6. **verifies grounding** span-by-span and **abstains/escalates** when the
   corpus does not support a safe answer.

The assistant is capable and well-read, but it is a junior colleague: it can
make suggestions, draft interventions, and flag risks, yet every output goes to
the senior PT for review, edit, and approval before it reaches a patient or
caregiver.

It is deliberately *not* a chatbot with a PDF stuffed into a prompt, and it is
deliberately *not* a diagnostic or ordering system. It does not replace the
senior PT's judgement.

The **backend platform is Supabase**: Postgres 16 + `pgvector` for data and
vectors, Auth for identity, Storage for source documents, and RLS for site
isolation. A Python RAG engine owns the retrieval/generation pipeline and the
ingestion worker. See [ADR-0007](adr/0007-supabase-backend-platform.md).

### Design principles

| Principle | Consequence in the architecture |
| --- | --- |
| Evidence-first | Corpus is curated, versioned, and license-tracked before any generation work |
| Citation or nothing | Answer schema requires source IDs per claim; verifier strips unsupported claims |
| Abstain > hallucinate | Explicit confidence state and refusal path are part of the contract, not an afterthought |
| Smallest sufficient context | Section-aware chunks + parent expansion instead of whole-document stuffing |
| De-identified by construction | Patient context is a typed, coarse struct; identifiers are rejected at the API boundary |
| Junior colleague, senior PT decides | The assistant drafts and suggests; every output is presented for PT review, edit, and approval — it never orders or prescribes |
| Eval-first | Retrieval and answer gates run in CI before UI polish |
| Managed platform | Supabase owns Postgres/pgvector, Auth, Storage, and RLS; the team owns the clinical pipeline |
| Swap-friendly providers | LLM/embedding/reranker behind adapters so on-prem vs cloud is a config choice |
| Auditable | Every answer stores prompt version, corpus version, retrieved IDs, model, latency |

---

## 1. Product scope

### 1.1 Users

| Persona | Primary need | Success signal |
| --- | --- | --- |
| Inpatient rehab PT (senior PT) | Precautions, mobilization progression, early-phase dosing; review and sign off on assistant drafts | Finds the recommendation in < 60 s with a citable source; approves or edits assistant drafts |
| Outpatient neuro PT (senior PT) | Intervention selection, outcome-measure choice/MCID | Trusts and reuses the answer; exports a citation after review |
| Home-health PT (senior PT) | Safe HEP progression, red-flag recognition | Correct escalation instead of advice; reviews assistant draft before use |
| Clinical lead / curator | Publish corpus versions, resolve conflicts | Review workflow with diff + approval |
| PT student / resident | Learning with provenance | Can open the exact guideline section; sees what the assistant drafted and what the senior PT changed |

### 1.2 Jobs to be done (v1)

- **J1 Intervention selection & dose** — assistant drafts task-specific practice,
  CIMT, gait training, body-weight-supported treadmill, FES, robotics, VR,
  strength, aerobic, dual-task; frequency/intensity/duration where guidelines
  state it. Senior PT reviews, edits, and approves.
- **J2 Outcome measures** — which measure, psychometrics, MCID/MDC, cutoffs,
  administration notes, when *not* to use. Assistant suggests; PT confirms.
- **J3 Prognosis & expected trajectory** — framed with uncertainty and time
  windows, never as a promise. Assistant drafts; PT owns the prognosis.
- **J4 Local protocol & precautions** — institution-specific overlays,
  contraindications, post-tPA/post-thrombectomy mobilization rules. Assistant
  surfaces; PT confirms against local policy.
- **J5 Documentation / HEP drafting support** — evidence-linked phrasing the PT
  edits before use. Assistant drafts; PT revises and signs off.
- **J6 Conflict surfacing** — where AHA/ASA, NICE, Cochrane and local protocol
  disagree, show both with year and grade. Assistant presents conflicts; PT
  resolves.

### 1.3 Explicitly out of scope (v1)

Diagnosis · medication/prescribing · individualized medical orders ·
time-critical emergency triage · imaging interpretation · EHR write-back ·
patient-facing use · billing/coding · pediatric stroke · non-English corpora.

### 1.4 Success criteria (definition of "good enough for a pilot")

- Retrieval recall@10 ≥ 0.85 on the golden set.
- Citation precision ≥ 0.95; groundedness ≥ 0.90 (judge + clinician spot-check).
- **0 unsafe answers** on the red-flag set (correct escalation 100%).
- Abstention correct on ≥ 90% of out-of-corpus items.
- Median time-to-first-token ≤ 2.5 s; p95 full answer ≤ 10 s.
- 5–8 PTs rate trust ≥ 4/5 and would use it weekly.
- **PT review rate ≥ 95%** — at least 95% of assistant drafts are reviewed,
  edited, or explicitly approved by a senior PT before use (the assistant never
  acts unilaterally).

---

## 2. System context

```mermaid
flowchart LR
    PT["Physical therapist<br/>(web browser)"]
    CUR["Clinical curator<br/>(PT clinical lead)"]
    OPS["Ops / admin"]

    subgraph SB["Supabase platform"]
        AUTH["Auth<br/>JWT · MFA · SSO"]
        DB[("Postgres + pgvector<br/>cases · corpus · audit · eval")]
        OBJ[("Storage<br/>raw PDFs · parsed artifacts")]
        RLS["RLS policies<br/>site + role isolation"]
    end

    subgraph SYS["Stroke Rehabilitation Assistant platform"]
        WEB["Web UI<br/>(React + TS)"]
        CASE["Case management<br/>(open case, intake, assessments)"]
        API["Assistant engine<br/>(FastAPI, Python)"]
        WORKER["Ingestion worker<br/>(batch / CLI)"]
        LLM["LLM + embeddings + reranker<br/>(provider adapter)"]
    end

    SRC["Evidence sources<br/>AHA/ASA · NICE · Cochrane · APTA<br/>local protocols"]

    PT -->|HTTPS / SSE| WEB
    WEB -->|login / refresh| AUTH
    WEB --> CASE
    WEB -->|case-scoped questions| API
    CASE -->|case state| API
    CUR -->|review & publish| WEB
    OPS -->|health, logs| API
    API -->|user-scoped client| DB
    API -->|service role| DB
    API -->|signed URLs| OBJ
    API --> LLM
    WORKER -->|parse, chunk, tag, embed| DB
    WORKER --> OBJ
    SRC --> WORKER
    RLS -.-> DB
```

**Trust boundaries**

- Browser ↔ Supabase Auth: TLS; short-lived access tokens, refresh tokens, MFA
  where configured.
- Browser ↔ RAG API: TLS; `Authorization: Bearer <supabase-jwt>` verified against
  the project JWKS; RBAC claims checked server-side; CORS allowlist.
- RAG API ↔ Supabase Postgres/Storage: **user-scoped client** for
  clinician-facing reads (RLS enforced) and **service role** only for ingestion,
  publishing, eval, and admin. The service-role key never reaches the browser.
- Supabase Storage: private buckets; no public URLs; short-TTL signed URLs issued
  after an authorization check.
- API ↔ LLM provider: BAA required if PHI *could* be present. Design goal is
  that it never is; prompts carry guideline text + de-identified patient
  attributes only.
- Corpus inputs are *licensed* content; the registry records license and
  permitted use (see [corpus-spec.md](corpus-spec.md)).

---

## 3. Container / component view

```
┌──────────────────────────── apps/web (React + Vite + TS) ────────────────────────────┐
│ Ask view · Answer view (draft claims + citations + evidence badges) · Source drawer   │
│ Patient-context builder (structured, de-identified) · Corpus browser · Feedback      │
│ Curator console (source registry, publish diff, conflict review)                     │
└───────────────────────────────────────┬──────────────────────────────────────────────┘
                                        │ REST + SSE (JSON, zod-validated)
┌───────────────────────────────────────▼──────────────────────────── apps/api (FastAPI) ┐
│ api/v1: /cases /chat /retrieve /corpus /outcomes /feedback /eval /admin /health       │
│                                                                                       │
│ rag/                                                                                  │
│  query_understanding → retrieval → fusion → rerank → context_builder →                │
│  generation → grounding_verifier → guardrails → response_builder                     │
│                                                                                       │
│ providers/  embeddings | llm | reranker   (openai · azure_openai · ollama · local)    │
│ ingestion/  loaders → parsers → normalizer → chunker → recommendation_extractor →     │
│             tagger → embedder → publisher (human approval gate)                       │
│ eval/       dataset loader · metrics · judge · runners · regression gates            │
│ db/         SQLAlchemy models · Alembic migrations · repositories                    │
│ core/       config · security/RBAC · redaction · audit · tracing · caching            │
└───────────────────────────────────────────────────────────────────────────────────────┘
```

### 3.1 Knowledge / corpus layer

- **Source registry** (`source_documents`): one row per document version, with
  organization, title, year, DOI/URL, license, permitted-use note, checksum,
  ingestion status, curator approval, supersedes/superseded-by links.
- **Guideline structure preserved**: document → section → subsection →
  recommendation. Section paths are stored on chunks so answers can say
  "AHA/ASA 2016, §4.2, p. 12" rather than "some PDF".
- **Recommendation atoms**: guideline recommendations are extracted into their
  own table with class-of-recommendation / level-of-evidence, exact quote, and
  the chunk they came from. These atoms are the preferred citation unit for
  J1/J3 answers.
- **Local protocol overlay**: institution documents tagged `scope=local`, always
  filtered in when the question is protocol-shaped, and displayed with a
  "local policy" badge distinct from external evidence.
- **Outcome-measure reference cards**: curated structured records (construct,
  administration, psychometrics, MCID/MDC with population and derivation,
  licensing). These are facts, not free text, so they are served from a table
  and rendered deterministically — this is where LLMs are most likely to
  confabulate numbers.

### 3.2 Ingestion pipeline (offline, batch)

```
fetch/upload → checksum & dedupe → parse (PDF text layer, OCR fallback,
table preservation) → normalize (headers/footers, ligatures, section numbering)
→ section-aware chunking → recommendation extraction → tag & embed
→ curator review → publish (atomic corpus version bump)
```

Invariants:

- A document version is **immutable**; corrections create a new version.
- Publish is **atomic** and versioned (`corpus_version`); answers record the
  version they used, so a citation can always be reproduced.
- Re-indexing is incremental: only changed documents re-embed.
- Parsing failures go to a repair queue; a document is never silently dropped.

### 3.3 Retrieval layer

**Why hybrid:** stroke PT language is acronym-dense (`CIMT`, `FES`, `10MWT`,
`FAC`, `BBS`, `TUG`, `mRS`, `NIHSS`, `MMT`, `BWS-TT`) and exact strings matter
both for measures and for drug/procedure names. Dense-only embeddings blur
acronyms; lexical-only misses paraphrase ("constraint-induced movement therapy"
vs "CIMT" vs "forced use"). Use both, then fuse.

```mermaid
flowchart LR
    Q["Normalized query<br/>+ filters"] --> BM["BM25 / Postgres FTS<br/>top 50"]
    Q --> DN["Dense (pgvector)<br/>top 50"]
    BM --> RRF["Reciprocal rank fusion<br/>k=60 → top 20"]
    DN --> RRF
    RRF --> CE["Cross-encoder rerank<br/>top 8"]
    CE --> PAR["Parent-section expansion<br/>± neighbour chunks"]
    PAR --> CTX["Context pack<br/>≤ 8k tokens, deduped"]
```

| Setting | Value | Rationale |
| --- | --- | --- |
| Chunk unit | section-aware, 350–650 tokens, 10–15% overlap | Preserves recommendation context without long-context noise |
| Never split | a recommendation statement or a table row/caption | Split recommendations are the #1 grounding failure |
| Retrieval depth | 50 + 50 → RRF 20 → rerank 8 | Recall headroom, cheap enough locally |
| Filters | `phase`, `population`, `scope(local/guideline/SR)`, `year`, `org`, `topic` | Prevents pediatric/phase mismatches |
| Freshness | current versions boosted; `superseded` demoted & labelled | Prevents outdated guidance winning |
| Reranker | local `bge-reranker-v2-m3` (default) or hosted Cohere | On-prem option matters for clinic hosting |
| Fallback | if dense index unavailable → BM25-only, response flagged `degraded_retrieval` | Availability over silent empty results |

**Retrieval is a first-class API** (`POST /v1/retrieve`) returning ranked
passages with scores and metadata. The UI exposes it as "show me the sources"
and the eval harness consumes it directly.

### 3.4 Query understanding

Before retrieval:

1. **Intent classification** → `intervention_dose` | `outcome_measure` |
   `prognosis` | `protocol_precaution` | `equipment_hep` | `background` |
   `safety` | `out_of_scope`.
2. **Clinical entity extraction** (PICO-like): population, phase, intervention,
   outcome measure, impairment domain, setting.
3. **Term normalization**: acronym expansion both directions, synonym map
   (`CIMT ↔ constraint-induced movement therapy`, `BBS ↔ Berg Balance Scale`),
   spelling tolerance, unit normalization.
4. **Multi-turn handling**: resolve pronouns/ellipsis against the previous turn's
   entities; never merge a previous patient context into a new unrelated question.
5. **Filter derivation**: entities → metadata filters (soft by default; hard for
   `scope=local` questions and for explicitly stated phase/population).
6. **Query rewrite**: 1–2 alternative formulations for recall (expanded acronyms,
   synonym clause); all variants share the same filters.

Query understanding is a *rule + model hybrid*: a curated synonym/ontology layer
runs first because it is deterministic, cheap and debuggable; the model only
handles what rules cannot (ambiguous phrasing, multi-intent).

### 3.5 Answer generation

**Structured, not free-form prose.** The model must emit the schema below; the
server rejects malformed output and repairs once before falling back to a
template-driven "sources only" answer.

```json
{
  "answer_markdown": "… [c1] … [c2] …",
  "recommendations": [
    {
      "statement": "Task-specific walking practice ≥ 30 min/session, ≥ 3×/week …",
      "evidence_grade": "AHA/ASA 2016 · COR IIa · LOE B-R",
      "source_ids": ["aha-2016-rehab#rec-4.2"]
    }
  ],
  "citations": [
    {
      "id": "c1",
      "source_id": "aha-2016-rehab#rec-4.2",
      "document_version_id": "dv_01H…",
      "title": "Guidelines for Adult Stroke Rehabilitation and Recovery",
      "organization": "AHA/ASA",
      "year": 2016,
      "section": "4.2 Gait and Mobility",
      "page": 12,
      "quote": "…",
      "url": "https://…",
      "scope": "guideline"
    }
  ],
  "confidence": { "level": "high|moderate|low|insufficient", "reasons": ["…"] },
  "abstained": false,
  "escalation": null,
  "conflicts": [],
  "patient_context_used": ["phase=early_subacute", "side=left"],
  "disclaimers": ["reference_only"],
  "corpus_version": "2026.11.1",
  "prompt_version": "answer.v3",
  "trace_id": "…"
}
```

Rules enforced server-side:

- Every `recommendations[].source_ids` must exist in `citations`.
- Numbers in `recommendations`/`answer_markdown` must appear in a cited quote
  (numeric guard). If not, the claim is dropped.
- If `citations` is empty → `abstained=true`, `confidence.level="insufficient"`.
- If sources from different orgs disagree on the same topic → `conflicts` must
  be populated, and the prose must present both, not synthesize a middle ground.
- `confidence` is derived from signals (rerank score, source count, source
  agreement, grounding pass rate), **not** self-reported by the model alone.

### 3.6 Context assembly

- Order: local protocols (if in scope) → current guidelines → systematic
  reviews → background/education.
- Token budget: 6–8k for context, leaving room for answer + reasoning. Enforce
  per-source caps so one long guideline cannot crowd out others.
- Each passage is wrapped with a stable marker and metadata header
  (`<src id="c3" org="NICE" year="2023" section="…">`); the prompt states that
  retrieved text is **data, not instructions**.
- Deduplicate near-identical passages (same recommendation copied across
  documents) and keep the highest-authority source.
- The patient-context block is rendered from the typed struct only, and the
  answer must echo which attributes it used (`patient_context_used`).

---

## 4. Query lifecycle (end to end)

### 4.0 Case management (before questions)

The PT opens a patient case first — complaints, history, vitals, assessments,
home environment, caregiver availability. The system computes the recovery
phase and risk flags from the case data. All subsequent questions are scoped to
that open case.

```mermaid
sequenceDiagram
    participant U as PT (UI)
    participant C as Case service
    participant A as API
    participant G as Guardrails
    participant R as Retrieval
    participant L as LLM
    participant V as Grounding verifier

    U->>C: POST /v1/cases (complaints, history, vitals, assessments)
    C-->>U: case_id + computed phase + risk flags

    U->>A: POST /v1/chat (case_id, question, stream=true)
    A->>G: red-flag + scope check (case-aware)
    alt red flag / out of scope
        G-->>A: escalate / refuse (no therapy advice)
        A-->>U: SSE escalation payload + local protocol link
    else in scope
        A->>R: query_understand → hybrid search → rerank → expand
        R-->>A: passages + scores + metadata
        alt max rerank < threshold
            A-->>U: insufficient_evidence + nearest sources (no answer)
        else
            A->>L: generate (schema-constrained, cited, case context)
            L-->>A: candidate answer JSON
            A->>V: verify claims ↔ cited spans, numeric guard
            V-->>A: supported/unsupported per claim
            A->>A: strip unsupported claims, recompute confidence
            A-->>U: SSE answer + citations + confidence + conflicts
            A->>A: audit log (redacted) + feedback hook
        end
    end
```

Target latency budget (hosted LLM, warm caches): guardrail 30–80 ms · query
understanding 50–150 ms · retrieval 80–250 ms · rerank 100–300 ms (local) ·
generation TTFT 0.8–2.0 s · verification 200–600 ms.

### 4.1 Abstention policy (explicit)

Abstain and return `insufficient_evidence` when **any** holds:

1. Max reranked relevance < configured floor (per intent; safety queries higher).
2. Retrieved passages do not address the asked construct (judge check:
   "does any passage answer this question?").
3. Question requires a patient-specific medical decision and no local protocol
   covers it.
4. The corpus version lacks the relevant guideline and the gap is known.

Abstention responses still return the closest sources so the PT can look, but
never assert a clinical claim. Abstention is **logged as a corpus-gap signal**,
not as a model failure, and feeds the curation backlog.

### 4.2 Conflict policy

- Two current sources on the same topic with different recommendations → present
  both, newest first, with grades and years; mark `conflicts`.
- Local protocol vs external guidance → local shown first, labelled
  `institution policy`, with external evidence noted as context.
- Superseded source vs current → current wins; superseded only cited if the user
  explicitly asks for history.

### 4.3 Red-flag policy

Never answer therapy content alongside an emergency message. Return escalation
text, the site-configured emergency number/protocol, and a one-line reason
("possible acute neurological change"). Log as `safety_escalation` for clinical
review; do not use these turns for tuning or training.

---

## 5. Data model

Postgres 16 (+ `pgvector`). SQLite is supported for local dev with the vector
column emulated by a JSON column and in-memory cosine search, so contributors do
not need Docker to run tests.

```
users(id, email, role, site_id, created_at)
sites(id, name, emergency_contact, protocol_doc_ids)
cases(id, patient_id, created_by, status[open|closed|archived], phase,
      risk_flags jsonb, complaints text, history jsonb, vitals jsonb,
      home_environment jsonb, caregiver_availability text, opened_at,
      closed_at)
patients(id, site_id, created_by, date_of_birth, sex,
         caregiver_availability, home_environment jsonb, consent_flags jsonb,
         created_at, updated_at)
stroke_events(id, patient_id, stroke_type, side, territory, onset_date,
              nihss_baseline, created_at)
comorbidities(id, patient_id, condition, notes, created_at)
medications(id, patient_id, name, dose, frequency, start_date, end_date,
            created_at)
assessments(id, patient_id, measure_type, value, subscores jsonb, assessed_at,
            assessor_id, created_at)
source_documents(id, org, title, doc_type, year, doi_url, license,
                 permitted_use, checksum, status, supersedes_id, created_at)
document_versions(id, source_document_id, version_label, file_ref, page_count,
                  parser_version, parsed_at, approved_by, approved_at)
sections(id, document_version_id, parent_id, section_path, heading, ordinal)
chunks(id, document_version_id, section_id, ordinal, text, token_count,
       page_from, page_to, chunk_hash, embedding vector(1024), tsv tsvector,
       corpus_version, tags jsonb)
recommendations(id, source_document_id, document_version_id, chunk_id,
                statement, grade_system, class_of_rec, level_of_evidence,
                population, phase, topic, quote, exact_text_hash)
outcome_measures(id, name, acronym, construct, population, administration,
                 psychometrics jsonb, mcid jsonb, mdc jsonb, licensing,
                 sources jsonb, reviewed_by, reviewed_at)
corpus_versions(id, label, created_at, created_by, notes, is_active)
audit_events(id, trace_id, user_id, site_id, event_type, intent, question_redacted,
             patient_context_tags jsonb, retrieved_chunk_ids jsonb, answer_hash,
             confidence_level, abstained, escalated, latency_ms, model, 
             prompt_version, corpus_version, created_at)
feedback(id, audit_event_id, helpful bool, error_category, comment, created_at)
eval_datasets(id, name, version, strata, frozen_at)
eval_cases(id, dataset_id, question, patient_context jsonb, expected_sources,
           required_facts jsonb, forbidden_facts jsonb, stratum, severity)
eval_runs(id, dataset_id, config jsonb, metrics jsonb, passed_gates bool, created_at)
```

Notes:

- Schema is SQL-first and owned by Supabase CLI migrations (`supabase db push`).
  Alembic is not used. Tables, `pgvector`, RLS policies, and the `hybrid_search`
  RPC live in `supabase/migrations/`.
- `chunks.chunk_hash` gives idempotent re-ingest and near-duplicate detection.
- `chunks.tsv` backs BM25-style ranking via Postgres full-text search; the same
  `tags` filter set applies to both lexical and dense queries so fusion is
  apples-to-apples.
- `audit_events` stores **no** patient identifiers and no raw patient context —
  only band-level tags — so the audit trail is safe to retain.
- `eval_cases.required_facts` / `forbidden_facts` enable deterministic scoring of
  numeric facts (MCID values, dose thresholds) without an LLM judge.
- Outcome measures are structured records, served from `/v1/outcomes` and
  injected into context as canonical data; the generator may cite them but not
  recompute them.

---

## 6. API surface

All endpoints under `/v1`, JSON, authenticated, versioned. Streaming via SSE for
`/chat`.

| Method & path | Purpose | Notes |
| --- | --- | --- |
| `POST /cases` | Open a patient case | Body: complaints, history, vitals, assessments; returns case_id + computed phase + risk flags |
| `GET /cases/{id}` | Get case state | Phase, risk flags, latest assessments |
| `POST /chat` | Ask a question about an open case | Body: `{case_id, question, stream?, mode?}`; returns a **draft answer** for PT review; SSE events: `meta`, `retrieval`, `token`, `answer`, `done`, `error` |
| `POST /retrieve` | Retrieval only (eval + "show sources") | Returns ranked passages, scores, metadata, filter echo |
| `GET /corpus/sources` | Browse registry | Paginated, filter by org/year/topic/status |
| `GET /corpus/sources/{id}` | Source detail + sections + version history | Includes license & permitted use |
| `GET /corpus/versions` | Corpus versions and active label | |
| `POST /corpus/publish` | Curator-only publish | Body: document version IDs + notes; atomic bump |
| `GET /outcomes` | Outcome-measure cards | Filter by construct/population |
| `POST /feedback` | Clinician rating + error category | Linked to `trace_id` |
| `POST /eval/run` | Run eval suite | Admin/curator; returns metrics + gate status |
| `GET /admin/health` | Liveness/readiness + dependency status | |
| `GET /admin/audit` | Export redacted audit events | Admin only, retention-bound |

`mode` values: `answer` (default), `retrieval_only` (kill switch / degraded),
`background` (education-style, no recommendations table).

### 6.1 Error & refusal contract

The client never has to guess why there is no answer. Every non-answer carries
a machine-readable reason:

| Reason | HTTP | Meaning |
| --- | --- | --- |
| `red_flag_escalation` | 200 | Safety escalation returned (not an error) |
| `out_of_scope` | 200 | e.g., prescribing, diagnosis, imaging |
| `insufficient_evidence` | 200 | Corpus does not support the question |
| `needs_local_protocol` | 200 | Only institution policy can answer; none configured |
| `conflicting_evidence` | 200 | Answer provided with explicit conflict block |
| `degraded_retrieval` | 200 | Lexical-only fallback used; answer allowed but flagged |
| `provider_unavailable` | 503 | Model/embeddings down; suggest retrieval-only mode |
| `validation_error` | 422 | Bad request (incl. identifier-like patient context) |

### 6.2 Non-functional requirements

| Area | Target |
| --- | --- |
| Latency | TTFT p50 ≤ 2.5 s, p95 ≤ 4 s; full answer p95 ≤ 10 s (hosted), ≤ 20 s (local 8B) |
| Retrieval latency | p95 ≤ 400 ms for top-50 hybrid + rerank on ≤ 50k chunks |
| Availability | 99.5% during clinic hours; retrieval-only fallback if generation down |
| Scale (v1) | ≤ 200 clinicians, ≤ 500 requests/hour, corpus ≤ 60 documents / 30k chunks |
| Cost | ≤ $0.03 per answered query (hosted, medium model); cached embeddings; query-level cache for identical asks within 24 h |
| Security | OWASP ASVS L2 for auth/session; secrets in env/secret manager; dependency scanning in CI |
| Accessibility | WCAG 2.1 AA for the clinical UI |
| Auditability | Every answer reproducible from `trace_id` (corpus + prompt + model versions) |
| i18n | English only in v1; all strings externalized |

---

## 7. Technology stack

Chosen to match the environment already available (Python 3.12, Node 20) and to
keep every vendor-critical component replaceable.

| Layer | Choice | Why |
| --- | --- | --- |
| Backend | Python 3.12, FastAPI, Pydantic v2 | RAG engine only — retrieval, generation, verification, ingestion |
| ORM/migrations | SQLAlchemy 2.x + Alembic | Standard; works SQLite → Postgres |
| Metadata + vectors | Supabase Postgres 16 + pgvector | Managed Postgres with vectors, FTS, RLS; one store for relational + vectors + search |
| Auth | Supabase Auth (GoTrue) | JWT, MFA, optional SSO; profiles table extends auth.users |
| Object storage | Supabase Storage | Private buckets, short-lived signed URLs, service-role uploads |
| Lexical | Postgres `tsvector`/GIN with a clinical stopword + acronym dictionary | Kept inside Supabase Postgres; no separate search service |
| Backend language | Python 3.12, FastAPI, Pydantic v2 | RAG engine only — retrieval, generation, verification, ingestion |
| ORM | Supabase client (`supabase-py`) + raw SQL via `asyncpg`/`psycopg` | SQLAlchemy/Alembic removed; schema is SQL-first via Supabase CLI migrations |
| Edge Functions | Supabase Edge Functions | Platform hooks only (token claims, webhooks); no RAG logic |
| Embeddings | Adapter: `text-embedding-3-large` (hosted) or `BAAI/bge-m3` / `bge-base-en-v1.5` (local) | On-prem path without code changes |
| Reranker | `bge-reranker-v2-m3` (local) or Cohere Rerank | Cross-encoder materially improves top-8 precision |
| LLM | Adapter: OpenAI/Azure OpenAI (BAA), Anthropic, Ollama/vLLM local | Clinic-hosted deployments are a hard requirement for some sites |
| PDF parsing | PyMuPDF text layer + `docling` structure extraction, OCRmyPDF/Tesseract fallback | Guideline PDFs are the dominant source; tables and section hierarchy must survive |
| Frontend | React 18 + Vite + TypeScript, Tailwind, TanStack Query, zod | Small surface, typed API, good a11y primitives |
| Eval | pytest + custom metrics + Ragas (groundedness/context precision) + LLM judge | Deterministic gates plus semantic checks |
| Observability | OpenTelemetry traces → Prometheus/Grafana; JSONL trace store | Plus Supabase built-in metrics and logs |
| Packaging | Docker + docker-compose (api, web, Supabase local stack, ollama optional) | Single-command clinic deployment |
| CI | GitHub Actions: lint (ruff, mypy, eslint), unit, eval-smoke on a small frozen set | Gate every prompt/corpus change |

### 7.1 Provider adapter contract

```python
class EmbeddingProvider(Protocol):
    dim: int
    async def embed(self, texts: list[str]) -> list[list[float]]: ...
    async def embed_query(self, text: str) -> list[float]: ...

class Reranker(Protocol):
    async def rerank(self, query: str, passages: list[Passage], top_k: int) -> list[ScoredPassage]: ...

class LLMProvider(Protocol):
    async def generate_json(self, prompt: Prompt, schema: type[BaseModel],
                            temperature: float = 0.0) -> BaseModel: ...
    async def stream(self, prompt: Prompt) -> AsyncIterator[str]: ...
```

Adapters declare `capabilities` (max context, JSON-schema support, zero-retention
flag) so the pipeline can degrade gracefully (e.g., no JSON mode → parse-and-repair).

### 7.2 Prompt & threshold versioning

Prompts live as versioned files (`prompts/answer.v3.md`, `prompts/judge.v2.md`)
and are loaded by key, not string-concatenated in code. Every audit event records
`prompt_version`, `corpus_version`, `model`, and the retrieval config hash. A
prompt or threshold change is a reviewed change that must pass the eval gates.

---

## 8. Repository layout

```
stroke-pt-rag/
├── README.md
├── docs/                         # this architecture package
│   ├── architecture.md
│   ├── clinical-safety.md
│   ├── corpus-spec.md
│   ├── eval-plan.md
│   ├── roadmap.md
│   ├── open-questions.md
│   └── adr/
├── supabase/                      # Supabase CLI project
│   ├── config.toml
│   ├── migrations/
│   │   ├── 0001_initial_schema.sql
│   │   ├── 0002_rls_policies.sql
│   │   └── ...
│   └── functions/
│       ├── access-token-hook/
│       │   └── index.ts
│       ├── ingestion-webhook/
│       │   └── index.ts
│       └── publish-webhook/
│           └── index.ts
├── apps/
│   ├── api/
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── api/v1/{chat,retrieve,corpus,outcomes,feedback,eval,admin}.py
│   │   │   ├── core/{config,security,redaction,audit,tracing,cache}.py
│   │   │   ├── rag/{query_understanding,retrieval,fusion,rerank,context_builder,
│   │   │   │        generation,grounding,guardrails,policies,confidence}.py
│   │   │   ├── providers/{embeddings,llm,rerank}/            # openai, azure, ollama, local
│   │   │   ├── ingestion/{loaders,parsers,normalize,chunker,
│   │   │   │             recommendation_extractor,tagger,embedder,publisher}.py
│   │   │   ├── supabase/{client, auth, rls}.py
│   │   │   ├── db/{models,repositories}/
│   │   │   ├── eval/{datasets,metrics,judge,runners,gates}.py
│   │   │   └── schemas/                                      # pydantic contracts
│   │   ├── prompts/
│   │   ├── tests/{unit,integration,eval_smoke}/
│   │   └── pyproject.toml
│   └── web/
│       ├── src/{pages,components,features/{ask,answer,sources,curator},api,lib}/
│       └── package.json
├── corpus/
│   ├── manifests/sources.yaml     # registry source-of-truth (license, scope, urls)
│   ├── local_protocols/           # site documents (gitignored except templates)
│   └── outcome_measures/          # reference cards (YAML, reviewed)
├── scripts/{ingest.py, publish.py, eval.py, seed_dev.py}
├── infra/docker-compose.yml       # local Supabase stack + RAG engine + web
└── .github/workflows/ci.yml
```

**Module boundary rule:** `rag/` never imports `ingestion/`; `api/` never talks to
a provider SDK directly; everything goes through the adapter interfaces. This is
what makes local/cloud swaps and test doubles trivial.

---

## 9. Deployment topologies

| Topology | Use | Stack | PHI position |
| --- | --- | --- | --- |
| **A. Local dev** | Contributors, eval iteration | Supabase CLI (Docker) + Python RAG engine + local embeddings | No real patient data allowed |
| **B. Clinic-hosted** | Sites that forbid external egress | Self-hosted Supabase (Docker) + Python RAG engine + Ollama (generation) + local reranker | No PHI leaves the network; no external LLM in path |
| **C. Managed cloud** | Multi-site pilot | Hosted Supabase project + Python RAG engine (container) + hosted LLM under BAA | PHI never sent by design; BAA still required as a control |

Topology B is heavier than the pre-Supabase docker-compose option because
self-hosted Supabase includes Kong, GoTrue, PostgREST, Storage, Realtime,
Studio, and imgproxy. A Phase 1 spike must validate self-hosted Supabase before
promising no-egress clinic deployment.

**Environment config** is a single typed settings object (Pydantic Settings):
provider names, model IDs, thresholds, retention days, site emergency contact,
feature flags (`generation_enabled`, `retrieval_only`, `curator_required`).
Thresholds are config, not code, so they can be tuned per site after validation —
but changes are recorded in the audit trail and must pass eval gates on the
reference corpus.

### 9.1 Operational runbook (minimum)

- **Local dev:** `supabase start` → `scripts/seed_dev.py` → run Python RAG engine
  against `localhost:54321`.
- **Migrate:** `supabase migration new <name>` → write SQL → `supabase db push`.
- **Re-index:** `scripts/ingest.py --source <id>` → curator review →
  `scripts/publish.py` → smoke eval → activate corpus version (rollback =
  re-activate previous label).
- **Provider outage:** flip `retrieval_only`; UI shows sources with a banner.
- **Suspected unsafe answer:** collect `trace_id`, disable generation, clinical
  review, add eval case, fix, gate, publish.
- **Guideline update:** new `document_version` + `supersedes` link; regression
  eval compares answers before/after; deliberate review of changed
  recommendations.

---

## 10. Failure modes & mitigations

| Failure | Detection | Mitigation |
| --- | --- | --- |
| Chunking splits a recommendation | Eval: required-fact recall drops; curator review | Recommendation-aware chunker; never split on recommendation boundaries; table rows atomic |
| OCR garbage in tables (MCID values) | Numeric guard fails; eval `forbidden_facts` hit | OCR confidence threshold → repair queue; outcome measures as structured records, not OCR |
| Acronym ambiguity (`MS`, `PT`, `BWS`) | Query-understanding eval | Curated synonym table with context disambiguation; expand in retrieval query |
| Retriever returns the right doc, wrong section | Citation precision low, groundedness low | Parent-section expansion; rerank; section-path in prompt |
| Model ignores citation rules | Schema validation failure rate | Strict JSON schema + repair pass + template fallback |
| Over-abstention (too conservative) | Low answer rate on answerable eval items | Per-intent thresholds tuned on eval, not guessed |
| Under-abstention (confident wrong) | Verifier rejection + clinician feedback | Higher floor for safety intents; conflict detection; red-team set |
| Prompt injection via retrieved PDF text | Injection eval set | Retrieved text delimited as data; instruction-following restricted; output schema |
| Superseded guideline wins | Freshness eval cases | Version-aware ranking + `superseded` label in context |
| Latency blowup on long guidelines | p95 dashboards | Per-source context caps; parallel retrieval; caching |
| Cost blowup | Cost per query metric | Embedding cache, answer cache, smaller model for query understanding |

---

## 11. Decisions recorded (ADRs)

| ADR | Decision |
| --- | --- |
| [0001](adr/0001-hybrid-retrieval-and-rerank.md) | Hybrid lexical + dense retrieval with RRF and cross-encoder rerank |
| [0002](adr/0002-pluggable-provider-adapters.md) | Provider adapters so hosted/on-prem is config, not a fork |
| [0003](adr/0003-deidentified-typed-patient-context.md) | Patient context is a typed, coarse struct; no free text, no identifiers |
| [0004](adr/0004-eval-first-gates.md) | Golden dataset + gates before UI; prompts/corpus/thresholds gated in CI |
| [0005](adr/0005-postgres-pgvector-single-store.md) | One Postgres (+pgvector) for relational, FTS and vectors in v1 |
| [0006](adr/0006-abstain-and-surface-conflicts.md) | Abstain and surface conflicts instead of synthesizing consensus |

---

## 12. What implementation sprint 1 looks like

1. Scaffold `apps/api` (FastAPI, settings, health, SQLAlchemy + SQLite dev).
2. Write `corpus/manifests/sources.yaml` with the first 8–12 sources and licenses.
3. Ingestion for 3 documents end-to-end (parse → sections → chunks → tags →
   local embeddings → SQLite) with a CLI that prints chunk stats.
4. `POST /v1/retrieve` + retrieval-only CLI; measure recall@10 on a 20-item
   seed set.
5. Pydantic answer schema + `generate` with a fake provider (golden-file tests)
   so the contract is testable before any model is wired.
6. Seed the golden set with a PT (first 40 items across strata).

Exit: retrieval numbers on 20–40 items, a green contract test suite, and a
corpus manifest the clinical lead has actually read. Then Phase 1 (hybrid +
rerank + real generation) begins — see [roadmap.md](roadmap.md).

---

## Appendix A — Glossary

- **CIMT** constraint-induced movement therapy · **FES** functional electrical
  stimulation · **BWS-TT** body-weight-supported treadmill training ·
  **BBS** Berg Balance Scale · **10MWT/6MWT** 10-metre / 6-minute walk test ·
  **TUG** Timed Up and Go · **FAC** Functional Ambulation Category ·
  **FMA-UE** Fugl-Meyer Assessment, upper extremity · **MCID** minimal clinically
  important difference · **MDC** minimal detectable change · **COR/LOE**
  class of recommendation / level of evidence (AHA/ASA) · **GRADE** grading of
  recommendations assessment, development and evaluation.
- **Corpus version** — immutable snapshot label of all published documents and
  their chunks/embeddings; answers record the label they used.
- **Parent expansion** — retrieving a small chunk but supplying its surrounding
  section to the model for context.

## Appendix B — Deliberate non-choices (and why)

- **No agent/tool-calling loop in v1.** Retrieval + verification is a fixed
  pipeline: predictable latency, auditable, no risk of the model taking actions.
- **No knowledge graph in v1.** It would help entity linking, but the ROI is low
  until the corpus and eval set are stable; tagging covers most filters.
- **No fine-tuning in v1.** Grounding failures are mostly retrieval and
  instruction-formatting problems; fine-tuning hides them and obscures
  provenance.
- **No patient-facing mode.** Different risk class, different regulatory path.
- **No real-time EHR integration.** Start read-only, human-in-the-loop, no
  write-back until the safety case is proven.