# Supabase platform architecture

**Status:** Draft v0.2 · Updated 2026-11-25  
**Source of truth:** ADR-0007 (`Supabase as the backend platform`)  
**Scope:** How Supabase replaces the self-managed Postgres, Auth, and Storage layers,
and where the Python RAG engine fits.

## 1. Platform split

| Layer | Owned by | Technology |
|---|---|---|
| Identity & sessions | Supabase Auth (GoTrue) | JWT access tokens, refresh tokens, MFA, optional SSO |
| Relational data | Supabase Postgres 16 | Tables, views, functions, extensions |
| Full-text search | Supabase Postgres | `tsvector` + GIN, clinical stopword/acronym dictionary |
| Vector search | Supabase Postgres | `pgvector` (`vector(1024)`), HNSW/IVFFlat indexes |
| Object storage | Supabase Storage | Private buckets for raw PDFs + parsed artifacts |
| Row-level security | Supabase Postgres RLS | Site/role isolation, enforced per request |
| Edge Functions | Supabase Edge Functions | Platform hooks only (token claims, webhooks) |
| RAG pipeline | Python FastAPI engine | Retrieval, generation, verification, ingestion, eval |
| Client SDK | Frontend + Python engine | `@supabase/supabase-js` (browser), `supabase-py` (backend) |

The Python RAG engine is the **only** service that calls LLMs, runs guardrails,
verifies grounding, and orchestrates ingestion. Supabase is the data + identity
platform, not the RAG orchestrator.

---

## 2. Database schema (Supabase-native)

Migrations are written as plain SQL and applied with the Supabase CLI
(`supabase db push` / `supabase migration new`). **Alembic is not used** — the
schema is SQL-first and owned by Supabase.

### 2.1 Core tables

```sql
-- Enable extensions
create extension if not exists pgvector;
create extension if not exists pg_trgm;

-- Sites (clinic deployments)
create table sites (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  emergency_contact text,          -- phone / email for red-flag escalation
  protocol_doc_ids text[],         -- references source_documents.id
  created_at timestamptz default now()
);

-- Cases (open patient case: complaints, history, vitals, assessments)
create table cases (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  created_by uuid references profiles(id),
  status text not null default 'open' check (status in ('open','closed','archived')),
  phase text check (phase in ('acute','early_subacute','late_subacute','chronic')),
  risk_flags jsonb default '[]',   -- computed by deterministic engine
  complaints text,
  history jsonb default '{}',
  vitals jsonb default '{}',
  home_environment jsonb default '{}',
  caregiver_availability text check (caregiver_availability in ('none','part_time','full_time','unknown')),
  opened_at timestamptz default now(),
  closed_at timestamptz
);

create index cases_patient_idx on cases (patient_id, status);

-- User profiles (extends auth.users)
create table profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text,
  role text not null default 'clinician', -- viewer | clinician | curator | admin
  site_id uuid references sites(id),
  created_at timestamptz default now()
);

-- Source registry (one row per document)
create table source_documents (
  id uuid primary key default gen_random_uuid(),
  org text not null,
  title text not null,
  doc_type text not null,               -- guideline | systematic_review | outcome_measure | local_protocol | background
  year int,
  doi_url text,
  license text not null,
  permitted_use text not null,          -- internal_reference | citation_only | restricted_no_storage
  tier text not null,                   -- T1 | T2 | T3 | T4 | T5
  checksum text not null,
  status text not null default 'draft', -- draft | parsed | in_review | approved | published | retired
  supersedes_id uuid references source_documents(id),
  created_by uuid references profiles(id),
  created_at timestamptz default now()
);

-- Document versions (immutable)
create table document_versions (
  id uuid primary key default gen_random_uuid(),
  source_document_id uuid references source_documents(id) on delete cascade,
  version_label text not null,
  file_ref text not null,               -- Supabase Storage path
  page_count int,
  parser_version text,
  parsed_at timestamptz,
  approved_by uuid references profiles(id),
  approved_at timestamptz,
  created_at timestamptz default now()
);

-- Section hierarchy
create table sections (
  id uuid primary key default gen_random_uuid(),
  document_version_id uuid references document_versions(id) on delete cascade,
  parent_id uuid references sections(id),
  section_path text not null,           -- e.g. "4.2 Gait and Mobility"
  heading text not null,
  ordinal int not null
);

-- Chunks (text + vector + FTS)
create table chunks (
  id uuid primary key default gen_random_uuid(),
  document_version_id uuid references document_versions(id) on delete cascade,
  section_id uuid references sections(id),
  ordinal int not null,
  text text not null,
  token_count int not null,
  page_from int,
  page_to int,
  chunk_hash text not null,             -- idempotent re-ingest + near-duplicate detection
  embedding vector(1024),
  tsv tsvector generated always as (to_tsvector('english', text)) stored,
  corpus_version text not null,
  tags jsonb not null default '{}',
  created_at timestamptz default now()
);

create index chunks_embedding_idx on chunks using hnsw (embedding vector_cosine_ops);
create index chunks_tsv_idx on chunks using gin (tsv);
create index chunks_doc_idx on chunks (document_version_id);
create index chunks_section_idx on chunks (section_id);

-- Recommendation atoms (curator-approved)
create table recommendations (
  id uuid primary key default gen_random_uuid(),
  source_document_id uuid references source_documents(id),
  document_version_id uuid references document_versions(id),
  chunk_id uuid references chunks(id),
  statement text not null,
  grade_system text,
  class_of_rec text,
  level_of_evidence text,
  population text,
  phase text,
  topic text,
  quote text not null,
  exact_text_hash text not null,
  created_by uuid references profiles(id),
  created_at timestamptz default now()
);

-- Outcome-measure cards (structured facts, not free text)
create table outcome_measures (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  acronym text not null,
  construct text not null,
  population text not null,
  administration text,
  psychometrics jsonb default '{}',
  mcid jsonb default '{}',
  mdc jsonb default '{}',
  licensing text,
  sources jsonb default '[]',           -- [{source_id, quote}]
  reviewed_by uuid references profiles(id),
  reviewed_at timestamptz,
  status text default 'draft',
  created_at timestamptz default now()
);

-- Corpus versions (atomic publish labels)
create table corpus_versions (
  id uuid primary key default gen_random_uuid(),
  label text not null unique,
  created_by uuid references profiles(id),
  notes text,
  is_active boolean default false,
  created_at timestamptz default now()
);

-- Audit events (no PHI, redacted question text only)
create table audit_events (
  id uuid primary key default gen_random_uuid(),
  trace_id text not null,
  user_id uuid references profiles(id),
  site_id uuid references sites(id),
  event_type text not null,             -- chat | retrieve | escalate | ingest | publish | feedback
  intent text,
  question_redacted text,
  patient_context_tags jsonb default '{}',
  retrieved_chunk_ids uuid[] default '{}',
  answer_hash text,
  confidence_level text,
  abstained boolean default false,
  escalated boolean default false,
  latency_ms int,
  model text,
  prompt_version text,
  corpus_version text,
  created_at timestamptz default now()
);

-- Clinician feedback
create table feedback (
  id uuid primary key default gen_random_uuid(),
  audit_event_id uuid references audit_events(id),
  helpful boolean,
  error_category text,
  comment text,
  created_at timestamptz default now()
);

-- Eval datasets / cases / runs
create table eval_datasets (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  version text not null,
  strata jsonb default '[]',
  frozen_at timestamptz default now()
);

create table eval_cases (
  id uuid primary key default gen_random_uuid(),
  dataset_id uuid references eval_datasets(id),
  question text not null,
  patient_context jsonb default '{}',
  expected_sources text[] default '{}',
  required_facts jsonb default '[]',
  forbidden_facts jsonb default '[]',
  stratum text not null,
  severity text not null,
  created_at timestamptz default now()
);

create table eval_runs (
  id uuid primary key default gen_random_uuid(),
  dataset_id uuid references eval_datasets(id),
  config jsonb default '{}',
  metrics jsonb default '{}',
  passed_gates boolean default false,
  created_at timestamptz default now()
);
```

### 2.2 Row-level security (RLS)

All tables have RLS enabled. Policies are written so a request-scoped Supabase
client (using the caller's JWT) can only read what their role/site allows.

```sql
alter table profiles enable row level security;
alter table sites enable row level security;
alter table cases enable row level security;
alter table source_documents enable row level security;
alter table document_versions enable row level security;
alter table sections enable row level security;
alter table chunks enable row level security;
alter table recommendations enable row level security;
alter table outcome_measures enable row level security;
alter table corpus_versions enable row level security;
alter table audit_events enable row level security;
alter table feedback enable row level security;
alter table eval_datasets enable row level security;
alter table eval_cases enable row level security;
alter table eval_runs enable row level security;

-- Profiles: users read their own; admins/curators read all
create policy profiles_own on profiles for select
  using (auth.uid() = id);
create policy profiles_admin on profiles for all
  using (exists (select 1 from profiles p where p.id = auth.uid() and p.role = 'admin'));

-- Sites: everyone can read their own site; admins read all
create policy sites_own on sites for select
  using (id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000'));
create policy sites_admin on sites for all
  using (exists (select 1 from profiles p where p.id = auth.uid() and p.role = 'admin'));

-- Cases: read/write within own site (via patient)
create policy cases_site on cases for all
  using (exists (
    select 1 from patients p
    where p.id = cases.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Chunks: read only from active corpus version, filtered by site-relevant tags
create policy chunks_read on chunks for select
  using (
    corpus_version = (select label from corpus_versions where is_active limit 1)
    and (
      -- clinicians see guideline/T1-T3 + their site's local protocols
      (tags->>'scope')::text = 'local_protocol' and
      exists (
        select 1 from source_documents sd
        join profiles p on p.site_id is not null
        where sd.id = chunks.document_version_id::text::uuid -- simplified
        and p.id = auth.uid()
      )
      or (tags->>'scope')::text <> 'local_protocol'
    )
  );

-- Audit events: admin/curator only
create policy audit_admin on audit_events for all
  using (exists (select 1 from profiles p where p.id = auth.uid() and p.role in ('admin','curator')));

-- Service role bypasses RLS (used by ingestion, publishing, eval, admin)
-- The service-role key is never exposed to the browser.
```

> **Note:** The exact `chunks_read` filter is refined during implementation; the
> invariant is that clinicians never see another site's local protocols and
> never see superseded documents unless explicitly requesting history.

---

## 3. Auth

Supabase Auth (GoTrue) handles registration, login, password reset, and MFA.

### 3.1 User model

- `auth.users` holds the identity (email, password hash, confirmation).
- `profiles` extends it with `role` and `site_id`.
- Roles: `viewer`, `clinician`, `curator`, `admin`.

### 3.2 Custom JWT claims

A **custom access token hook** (Supabase Edge Function or GoTrue template)
injects `role` and `site_id` into every access token so the RAG engine can
authorize without an extra database round-trip:

```json
{
  "sub": "user-uuid",
  "email": "pt@clinic.example",
  "role": "clinician",
  "site_id": "site-uuid",
  "exp": 1795...
}
```

The RAG engine verifies the JWT against the Supabase project JWKS and extracts
claims. It then creates a **user-scoped Supabase client** with the bearer token
for all clinician-facing reads, so RLS applies automatically.

### 3.3 Service role

The `service_role` key is used only by:

- Ingestion worker (bulk inserts, embedding writes)
- Corpus publishing (atomic version bump)
- Eval runs (reading eval cases, writing results)
- Admin exports (audit viewer)

It is **never** in the frontend bundle and **never** used for per-user chat
traffic.

### 3.4 Pilot auth (open question Q2)

Default: local accounts + role table. If the clinic has Entra ID / Okta, a
Supabase SAML SSO adapter can be added behind the same `profiles` model without
changing the RAG engine.

---

## 4. Storage

Private buckets only. No public URLs.

| Bucket | Purpose | Access |
|---|---|---|
| `source-documents` | Raw uploaded/fetched PDFs | Service role only |
| `parsed-artifacts` | Normalized text, extraction JSON | Service role only |

### 4.1 Access pattern

1. Clinician asks for a source (e.g. "open original" in source drawer).
2. RAG engine checks authorization (user has access to the document version).
3. RAG engine issues a **short-lived signed URL** (e.g. 5 minutes) from Supabase
   Storage.
4. Browser fetches the PDF directly from Supabase Storage using the signed URL.

This keeps raw files out of the application server and avoids serving them
through the RAG engine.

---

## 5. Edge Functions (limited role)

Per ADR-0007, Edge Functions are **platform hooks only**. No RAG logic, no LLM
calls, no guardrails in Edge Functions in v1.

| Function | Trigger | Purpose |
|---|---|---|
| `access-token-hook` | Auth token issue | Inject `role`, `site_id` into JWT claims |
| `ingestion-webhook` | Storage insert | Validate uploaded file, enqueue ingestion in the Python worker |
| `publish-webhook` | Corpus version activate | Notify RAG engine / refresh cache |

All chat/retrieval/corpus logic stays in the Python FastAPI service.

---

## 6. Hybrid retrieval in Postgres

A `security invoker` RPC function performs hybrid search so RLS is respected:

```sql
create or replace function hybrid_search(
  p_query text,
  p_query_embedding vector(1024),
  p_site_id uuid,
  p_filters jsonb default '{}'::jsonb,
  p_limit int default 20
)
returns table (
  chunk_id uuid,
  document_version_id uuid,
  section_path text,
  text text,
  score float8,
  source text,
  tags jsonb
)
language plpgsql
security invoker
as $$
begin
  return query
  with lexical as (
    select c.id, ts_rank_cd(c.tsv, plainto_tsquery('english', p_query)) as rank
    from chunks c
    where c.corpus_version = (select label from corpus_versions where is_active limit 1)
      and (p_filters->>'topic')::text is null or c.tags @> jsonb_build_array(p_filters->>'topic')::jsonb
    order by rank desc
    limit 50
  ),
  dense as (
    select c.id, 1 - (c.embedding <=> p_query_embedding) as sim
    from chunks c
    where c.corpus_version = (select label from corpus_versions where is_active limit 1)
    order by c.embedding <=> p_query_embedding
    limit 50
  ),
  fused as (
    select id, (1.0 / (60.0 + row_number() over (order by rank desc))) as rrf_lexical
    from lexical
    union all
    select id, (1.0 / (60.0 + row_number() over (order by sim desc))) as rrf_dense
    from dense
  ),
  ranked as (
    select id, sum(rrf_lexical) as score
    from fused
    group by id
    order by score desc
    limit p_limit
  )
  select c.id, c.document_version_id, s.section_path, c.text, ranked.score,
         'hybrid' as source, c.tags
  from ranked
  join chunks c on c.id = ranked.id
  join sections s on s.id = c.section_id
  order by ranked.score desc;
end;
$$;
```

The Python RAG engine calls this RPC via the user-scoped Supabase client, then
runs cross-encoder reranking and parent expansion in Python before building the
context pack.

---

## 7. Python RAG engine integration

### 7.1 Supabase clients

```python
# User-scoped (chat / retrieve): RLS enforced
supabase_user = create_client(
    SUPABASE_URL,
    SUPABASE_ANON_KEY,
    headers={"Authorization": f"Bearer {user_jwt}"}
)

# Service role (ingestion / publish / eval / admin): bypasses RLS
supabase_service = create_client(
    SUPABASE_URL,
    SUPABASE_SERVICE_ROLE_KEY
)
```

### 7.2 Where each piece lives

| Responsibility | Location | Supabase dependency |
|---|---|---|
| Case management (open/intake) | RAG engine | `cases` table via user-scoped client, RLS |
| Auth verification | RAG engine middleware | JWKS verification, JWT claims |
| Chat/retrieval API | RAG engine | `hybrid_search` RPC via user-scoped client |
| Generation + verification | RAG engine | None (LLM provider adapter) |
| Grounding verifier | RAG engine | None (NLI/judge call) |
| Ingestion worker | RAG engine CLI | Service-role client, Storage signed upload URLs |
| Corpus publish | RAG engine CLI | Service-role client, `corpus_versions` insert |
| Eval runs | RAG engine CLI | Service-role client |
| Audit logging | RAG engine | `audit_events` insert via service role |
| Source file download | Browser ← Storage | Signed URL issued by RAG engine |

### 7.3 Repository layout (Supabase revision)

```
stroke-pt-rag/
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
│   ├── api/                       # Python FastAPI RAG engine
│   │   ├── app/
│   │   │   ├── main.py
│   │   │   ├── api/v1/{chat,retrieve,corpus,outcomes,feedback,eval,admin}.py
│   │   │   ├── core/{config,security,redaction,audit,tracing,cache}.py
│   │   │   ├── supabase/{client, auth, rls}.py
│   │   │   ├── rag/{query_understanding,retrieval,fusion,rerank,
│   │   │   │        context_builder,generation,grounding,guardrails,policies,confidence}.py
│   │   │   ├── providers/{embeddings,llm,rerank}/
│   │   │   ├── ingestion/{loaders,parsers,normalize,chunker,...}.py
│   │   │   ├── db/{models,repositories}/
│   │   │   ├── eval/{datasets,metrics,judge,runners,gates}.py
│   │   │   └── schemas/
│   │   ├── prompts/
│   │   ├── tests/{unit,integration,eval_smoke}/
│   │   └── pyproject.toml
│   └── web/
│       ├── src/{pages,components,features/{ask,answer,sources,curator},api,lib}/
│       └── package.json
├── corpus/
│   ├── manifests/sources.yaml
│   ├── local_protocols/           # gitignored except templates
│   └── outcome_measures/
├── scripts/{ingest.py, publish.py, eval.py, seed_dev.py}
├── infra/docker-compose.yml       # local Supabase stack + RAG engine + web
└── .github/workflows/ci.yml
```

---

## 8. Deployment topologies (Supabase revision)

| Topology | Use | Stack | PHI position |
|---|---|---|---|
| **A. Local dev** | Contributors, eval iteration | Supabase CLI (Docker) + Python RAG engine + local embeddings | No real patient data allowed |
| **B. Clinic-hosted** | Sites that forbid external egress | Self-hosted Supabase (Docker) + Python RAG engine + Ollama | No PHI leaves the network |
| **C. Managed cloud** | Multi-site pilot | Hosted Supabase project + Python RAG engine (container) + hosted LLM under BAA | PHI never sent by design; BAA still required |

Topology B is significantly heavier than the previous docker-compose-only
option because self-hosted Supabase includes Kong, GoTrue, PostgREST, Storage,
Realtime, Studio, and imgproxy. A Phase 1 spike must validate self-hosted
Supabase before promising no-egress clinic deployment.

---

## 9. Operational runbook (Supabase revision)

- **Local dev:** `supabase start` → seed seed_dev.py → run Python RAG engine
  against `localhost:54321`.
- **Migrate:** `supabase migration new <name>` → write SQL → `supabase db push`.
- **Re-index:** `scripts/ingest.py --source <id>` → curator review →
  `scripts/publish.py` → smoke eval → activate corpus version.
- **Provider outage:** flip `retrieval_only` feature flag; UI shows sources with
  banner.
- **Suspected unsafe answer:** collect `trace_id`, disable generation, clinical
  review, add eval case, fix, gate, publish.
- **Guideline update:** new `document_version` + `supersedes` link; regression
  eval compares answers before/after.

---

## 10. Security checklist (Supabase-specific)

- [ ] Service-role key stored in secret manager, never in frontend or git
- [ ] RLS enabled on every table; `pgTAP` tests in CI
- [ ] Storage buckets private; signed URLs short-lived
- [ ] JWT claims (`role`, `site_id`) validated by RAG engine middleware
- [ ] CORS allowlist on Supabase project (browser origin only)
- [ ] No PHI in `audit_events.question_redacted` (redaction filter tested)
- [ ] BAA/DPA in place before hosted production use
- [ ] Backup / PITR retention configured per site (Q4: 90 days default)
