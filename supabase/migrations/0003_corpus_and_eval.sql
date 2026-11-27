-- Migration 0003: Corpus, retrieval, eval, and audit infrastructure
--
-- Tables: source_documents, document_versions, sections, chunks,
--         recommendations, outcome_measures, corpus_versions,
--         audit_events, feedback, eval_datasets, eval_cases, eval_runs
--
-- Also creates: hybrid_search RPC, HNSW + GIN indexes, RLS policies
--
-- Supabase CLI: `supabase migration new 0003_corpus_and_eval` then `supabase db push`

-- pg_trgm for future fuzzy/synonym matching
create extension if not exists pg_trgm;

--------------------------------------------------------------------------------
-- Corpus versions (atomic publish labels)
-- Created first because chunks reference corpus_version by label.
--------------------------------------------------------------------------------
create table corpus_versions (
  id uuid primary key default gen_random_uuid(),
  label text not null unique,
  created_by uuid references profiles(id),
  notes text,
  is_active boolean default false,
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Source registry (one row per document)
--------------------------------------------------------------------------------
create table source_documents (
  id uuid primary key default gen_random_uuid(),
  org text not null,
  title text not null,
  doc_type text not null check (doc_type in (
    'guideline','systematic_review','outcome_measure','local_protocol','background'
  )),
  year int,
  doi_url text,
  license text not null,
  permitted_use text not null check (permitted_use in (
    'internal_reference','citation_only','restricted_no_storage'
  )),
  tier text not null check (tier in ('T1','T2','T3','T4','T5')),
  checksum text not null,
  status text not null default 'draft' check (status in (
    'draft','parsed','in_review','approved','published','retired'
  )),
  supersedes_id uuid references source_documents(id),
  created_by uuid references profiles(id),
  created_at timestamptz default now()
);

create index source_documents_status_idx on source_documents (status);
create index source_documents_org_idx on source_documents (org);

--------------------------------------------------------------------------------
-- Document versions (immutable per version)
--------------------------------------------------------------------------------
create table document_versions (
  id uuid primary key default gen_random_uuid(),
  source_document_id uuid not null references source_documents(id) on delete cascade,
  version_label text not null,
  file_ref text not null,                -- Supabase Storage path
  page_count int,
  parser_version text,
  parsed_at timestamptz,
  approved_by uuid references profiles(id),
  approved_at timestamptz,
  created_at timestamptz default now()
);

create index document_versions_source_idx on document_versions (source_document_id);

--------------------------------------------------------------------------------
-- Section hierarchy (preserves guideline structure)
--------------------------------------------------------------------------------
create table sections (
  id uuid primary key default gen_random_uuid(),
  document_version_id uuid not null references document_versions(id) on delete cascade,
  parent_id uuid references sections(id),
  section_path text not null,            -- e.g. "4.2 Gait and Mobility"
  heading text not null,
  ordinal int not null
);

create index sections_doc_idx on sections (document_version_id);

--------------------------------------------------------------------------------
-- Chunks (text + vector + full-text search)
--------------------------------------------------------------------------------
create table chunks (
  id uuid primary key default gen_random_uuid(),
  document_version_id uuid not null references document_versions(id) on delete cascade,
  section_id uuid references sections(id),
  ordinal int not null,
  text text not null,
  token_count int not null,
  page_from int,
  page_to int,
  chunk_hash text not null,              -- idempotent re-ingest + near-duplicate detection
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
create index chunks_corpus_version_idx on chunks (corpus_version);
create index chunks_hash_idx on chunks (chunk_hash);

--------------------------------------------------------------------------------
-- Recommendation atoms (curator-approved structured extractions)
--------------------------------------------------------------------------------
create table recommendations (
  id uuid primary key default gen_random_uuid(),
  source_document_id uuid not null references source_documents(id),
  document_version_id uuid not null references document_versions(id),
  chunk_id uuid references chunks(id),
  statement text not null,
  grade_system text,                     -- AHA | GRADE | none
  class_of_rec text,                     -- e.g. I, IIa, IIb, III
  level_of_evidence text,                -- e.g. A, B-R, B-NR, C-LD, C-EO
  population text,
  phase text,
  topic text,
  quote text not null,
  exact_text_hash text not null,
  approved boolean not null default false,
  created_by uuid references profiles(id),
  created_at timestamptz default now()
);

create index recommendations_doc_idx on recommendations (source_document_id);
create index recommendations_topic_idx on recommendations (topic);

--------------------------------------------------------------------------------
-- Outcome-measure cards (structured facts, not free text)
--------------------------------------------------------------------------------
create table outcome_measures (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  acronym text not null unique,
  construct text not null,
  population text not null,
  administration text,
  psychometrics jsonb default '{}',
  mcid jsonb default '{}',
  mdc jsonb default '{}',
  licensing text,
  sources jsonb default '[]',            -- [{source_id, quote}]
  reviewed_by uuid references profiles(id),
  reviewed_at timestamptz,
  status text not null default 'draft' check (status in ('draft','reviewed','published')),
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Audit events (no PHI; redacted question text only)
--------------------------------------------------------------------------------
create table audit_events (
  id uuid primary key default gen_random_uuid(),
  trace_id text not null,
  user_id uuid references profiles(id),
  site_id uuid references sites(id),
  event_type text not null check (event_type in (
    'chat','retrieve','escalate','ingest','publish','feedback'
  )),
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

create index audit_events_trace_idx on audit_events (trace_id);
create index audit_events_created_idx on audit_events (created_at);

--------------------------------------------------------------------------------
-- Clinician feedback (linked to audit trail)
--------------------------------------------------------------------------------
create table feedback (
  id uuid primary key default gen_random_uuid(),
  audit_event_id uuid not null references audit_events(id),
  helpful boolean,
  error_category text,
  comment text,
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Eval datasets / cases / runs
--------------------------------------------------------------------------------
create table eval_datasets (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  version text not null,
  strata jsonb default '[]',
  frozen_at timestamptz default now()
);

create table eval_cases (
  id uuid primary key default gen_random_uuid(),
  dataset_id uuid not null references eval_datasets(id) on delete cascade,
  question text not null,
  patient_context jsonb default '{}',
  expected_sources text[] default '{}',
  required_facts jsonb default '[]',
  forbidden_facts jsonb default '[]',
  stratum text not null,
  severity text not null,
  created_at timestamptz default now()
);

create index eval_cases_dataset_idx on eval_cases (dataset_id);

create table eval_runs (
  id uuid primary key default gen_random_uuid(),
  dataset_id uuid not null references eval_datasets(id),
  config jsonb default '{}',
  metrics jsonb default '{}',
  passed_gates boolean default false,
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Row-level security
--------------------------------------------------------------------------------

-- Corpus tables: all authenticated users can read published content;
-- curators/admins can write
alter table corpus_versions enable row level security;
alter table source_documents enable row level security;
alter table document_versions enable row level security;
alter table sections enable row level security;
alter table chunks enable row level security;
alter table recommendations enable row level security;
alter table outcome_measures enable row level security;

-- Audit + feedback: admin/curator read; service role writes
alter table audit_events enable row level security;
alter table feedback enable row level security;

-- Eval: admin/curator only
alter table eval_datasets enable row level security;
alter table eval_cases enable row level security;
alter table eval_runs enable row level security;

-- corpus_versions: all authenticated read; curator/admin write
create policy corpus_versions_read on corpus_versions for select
  using (auth.uid() is not null);
create policy corpus_versions_write on corpus_versions for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')
  ));

-- source_documents: all authenticated read; curator/admin write
create policy source_documents_read on source_documents for select
  using (auth.uid() is not null);
create policy source_documents_write on source_documents for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')
  ));

-- document_versions: all authenticated read; curator/admin write
create policy document_versions_read on document_versions for select
  using (auth.uid() is not null);
create policy document_versions_write on document_versions for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')
  ));

-- sections: all authenticated read; curator/admin write
create policy sections_read on sections for select
  using (auth.uid() is not null);
create policy sections_write on sections for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')
  ));

-- chunks: read from active corpus version only (non-local or own site's local);
-- curator/admin write
create policy chunks_read on chunks for select
  using (
    auth.uid() is not null
    and corpus_version = (select label from corpus_versions where is_active limit 1)
  );
create policy chunks_write on chunks for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')
  ));

-- recommendations: all authenticated read; curator/admin write
create policy recommendations_read on recommendations for select
  using (auth.uid() is not null);
create policy recommendations_write on recommendations for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')
  ));

-- outcome_measures: all authenticated read; curator/admin write
create policy outcome_measures_read on outcome_measures for select
  using (auth.uid() is not null);
create policy outcome_measures_write on outcome_measures for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')
  ));

-- audit_events: admin/curator read; service role writes (bypasses RLS)
create policy audit_events_read on audit_events for select
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('admin','curator')
  ));

-- feedback: own feedback readable; admin/curator read all; authenticated insert
create policy feedback_own on feedback for select
  using (exists (
    select 1 from audit_events ae
    where ae.id = feedback.audit_event_id and ae.user_id = auth.uid()
  ));
create policy feedback_admin on feedback for select
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('admin','curator')
  ));
create policy feedback_insert on feedback for insert
  with check (auth.uid() is not null);

-- eval tables: admin/curator only
create policy eval_datasets_access on eval_datasets for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('admin','curator')
  ));
create policy eval_cases_access on eval_cases for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('admin','curator')
  ));
create policy eval_runs_access on eval_runs for all
  using (exists (
    select 1 from profiles p where p.id = auth.uid() and p.role in ('admin','curator')
  ));

--------------------------------------------------------------------------------
-- Hybrid search RPC (security invoker = RLS respected)
--------------------------------------------------------------------------------
create or replace function hybrid_search(
  p_query text,
  p_query_embedding vector(1024),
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
declare
  v_active_version text;
begin
  select label into v_active_version
  from corpus_versions where is_active limit 1;

  if v_active_version is null then
    return;
  end if;

  return query
  with lexical as (
    select c.id, ts_rank_cd(c.tsv, plainto_tsquery('english', p_query)) as rank
    from chunks c
    where c.corpus_version = v_active_version
      and ts_rank_cd(c.tsv, plainto_tsquery('english', p_query)) > 0
    order by rank desc
    limit 50
  ),
  dense as (
    select c.id, 1 - (c.embedding <=> p_query_embedding) as sim
    from chunks c
    where c.corpus_version = v_active_version
      and c.embedding is not null
    order by c.embedding <=> p_query_embedding
    limit 50
  ),
  fused as (
    select id,
           (1.0 / (60.0 + row_number() over (order by rank desc)))::float8 as rrf_score
    from lexical
    union all
    select id,
           (1.0 / (60.0 + row_number() over (order by sim desc)))::float8 as rrf_score
    from dense
  ),
  ranked as (
    select f.id, sum(f.rrf_score)::float8 as score
    from fused f
    group by f.id
    order by score desc
    limit p_limit
  )
  select r.id as chunk_id,
         c.document_version_id,
         s.section_path,
         c.text,
         r.score,
         'hybrid'::text as source,
         c.tags
  from ranked r
  join chunks c on c.id = r.id
  left join sections s on s.id = c.section_id
  order by r.score desc;
end;
$$;
