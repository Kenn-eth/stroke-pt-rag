-- Migration 0001: Initial schema for patient management + auth profiles
-- Supabase CLI: `supabase migration new 0001_initial_schema` then `supabase db push`
-- Phase 1: data model, auth profiles, patient intake, assessment entry
-- NO AI tables here (corpus/chunks come in a later migration)

-- Enable extensions
create extension if not exists pgvector;
create extension if not exists pgcrypto;

--------------------------------------------------------------------------------
-- Auth extension: profiles table (extends auth.users)
--------------------------------------------------------------------------------
create table profiles (
  id uuid primary key references auth.users(id) on delete cascade,
  email text,
  role text not null default 'clinician' check (role in ('viewer','clinician','curator','admin')),
  site_id uuid,
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Sites (clinic deployments)
--------------------------------------------------------------------------------
create table sites (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  emergency_contact text,                 -- phone / email for red-flag escalation
  bp_systolic_min int default 90,         -- needs clinician validation
  bp_systolic_max int default 180,        -- needs clinician validation
  bp_diastolic_min int default 50,        -- needs clinician validation
  bp_diastolic_max int default 110,       -- needs clinician validation
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Patients
--------------------------------------------------------------------------------
create table patients (
  id uuid primary key default gen_random_uuid(),
  site_id uuid not null references sites(id),
  created_by uuid references profiles(id),
  -- De-identified demographics only (no names, MRN, phone, address in this table;
  -- contact details live in a separate encrypted store if required by site policy)
  date_of_birth date,
  sex text check (sex in ('male','female','other','unknown')),
  caregiver_availability text check (caregiver_availability in ('none','part_time','full_time','unknown')),
  home_environment jsonb default '{}',    -- {stairs, flooring, bathroom, lighting}
  consent_flags jsonb default '{}',       -- {data_sharing, llm_processing, caregiver_view}
  created_at timestamptz default now(),
  updated_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Stroke event
--------------------------------------------------------------------------------
create table stroke_events (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  stroke_type text not null check (stroke_type in ('ischemic','hemorrhagic','unknown')),
  side text not null check (side in ('left','right','bilateral','unknown')),
  territory text check (territory in ('mca','aca','pca','lacunar','brainstem','cerebellar','unknown')),
  onset_date date not null,
  nihss_baseline int check (nihss_baseline between 0 and 42),
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Comorbidities
--------------------------------------------------------------------------------
create table comorbidities (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  condition text not null,                -- e.g. hypertension, diabetes, atrial fibrillation
  notes text,
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Medications
--------------------------------------------------------------------------------
create table medications (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  name text not null,
  dose text,
  frequency text,
  start_date date,
  end_date date,
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Assessments (JSONB for flexible subscores)
--------------------------------------------------------------------------------
create table assessments (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  measure_type text not null,             -- nihss, mrs, barthel, fma_ue, fma_le, bbs, tug, mwt_10m, mwt_6m, mas, moca, arat
  value numeric,                          -- primary score
  subscores jsonb default '{}',           -- measure-specific subscores
  assessed_at timestamptz not null,
  assessor_id uuid references profiles(id),
  created_at timestamptz default now()
);

create index assessments_patient_idx on assessments (patient_id, assessed_at);
create index assessments_measure_idx on assessments (patient_id, measure_type);

--------------------------------------------------------------------------------
-- Exercise library (low-equipment, household items, phase-tagged)
--------------------------------------------------------------------------------
create table exercises (
  id uuid primary key default gen_random_uuid(),
  name text not null,
  body_region text not null check (body_region in ('ue','le','trunk','balance','gait','shoulder','cardiovascular','adl')),
  phase_tags text[] not null default '{}', -- {acute, early_subacute, late_subacute, chronic}
  equipment text[] not null default '{}',  -- {none, chair, water_bottle, step, towel, wall}
  precautions text[] not null default '{}',
  media_url text,                          -- Supabase Storage signed URL or external
  language text default 'en',
  created_by uuid references profiles(id),
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Plans (versioned; draft / approved / superseded)
--------------------------------------------------------------------------------
create table plans (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  version int not null default 1,
  status text not null default 'draft' check (status in ('draft','approved','superseded')),
  ai_output jsonb default '{}',           -- LLM draft (schema-validated)
  clinician_edits jsonb default '{}',     -- clinician's edits to the draft
  approved_by uuid references profiles(id),
  approved_at timestamptz,
  created_at timestamptz default now(),
  updated_at timestamptz default now(),
  unique (patient_id, version)
);

--------------------------------------------------------------------------------
-- Plan items (exercise prescriptions within a plan)
--------------------------------------------------------------------------------
create table plan_items (
  id uuid primary key default gen_random_uuid(),
  plan_id uuid not null references plans(id) on delete cascade,
  exercise_id uuid not null references exercises(id),
  dose text,                              -- e.g. "3x/wk, 30 min"
  progression_rule text,                  -- deterministic rule text
  precautions text[] default '{}',
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Sessions (visit notes + adherence)
--------------------------------------------------------------------------------
create table sessions (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  visit_date date not null,
  notes text,
  adherence_pct int check (adherence_pct between 0 and 100),
  red_flags text[] default '{}',
  created_by uuid references profiles(id),
  created_at timestamptz default now()
);

create index sessions_patient_idx on sessions (patient_id, visit_date);

--------------------------------------------------------------------------------
-- Alert events (red flags; override everything)
--------------------------------------------------------------------------------
create table alert_events (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  alert_type text not null,               -- neuro_deficit, chest_pain, dvt_signs, bp_out_of_range, seizure, fall_injury, other
  severity text not null default 'high' check (severity in ('high','critical')),
  resolved_by uuid references profiles(id),
  resolved_at timestamptz,
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Audit log (actor, action, entity, payload_hash, timestamp)
--------------------------------------------------------------------------------
create table audit_logs (
  id uuid primary key default gen_random_uuid(),
  actor_id uuid references profiles(id),
  action text not null,                   -- create, update, approve, reject, escalate
  entity text not null,                   -- patient, assessment, plan, session, alert
  entity_id uuid,
  payload_hash text,                      -- sha256 of redacted payload
  created_at timestamptz default now()
);

--------------------------------------------------------------------------------
-- Row-level security
--------------------------------------------------------------------------------
alter table profiles enable row level security;
alter table sites enable row level security;
alter table patients enable row level security;
alter table stroke_events enable row level security;
alter table comorbidities enable row level security;
alter table medications enable row level security;
alter table assessments enable row level security;
alter table exercises enable row level security;
alter table plans enable row level security;
alter table plan_items enable row level security;
alter table sessions enable row level security;
alter table alert_events enable row level security;
alter table audit_logs enable row level security;

-- Profiles: users read their own; admins/curators read all
create policy profiles_own on profiles for select
  using (auth.uid() = id);
create policy profiles_admin on profiles for all
  using (exists (select 1 from profiles p where p.id = auth.uid() and p.role = 'admin'));

-- Sites: clinicians read their own site; admins read all
create policy sites_own on sites for select
  using (id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000'));
create policy sites_admin on sites for all
  using (exists (select 1 from profiles p where p.id = auth.uid() and p.role = 'admin'));

-- Patients: read/write within own site
create policy patients_site on patients for all
  using (site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000'));

-- Stroke events, comorbidities, medications: inherit patient site via join
create policy stroke_events_site on stroke_events for all
  using (exists (
    select 1 from patients p where p.id = stroke_events.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));
create policy comorbidities_site on comorbidities for all
  using (exists (
    select 1 from patients p where p.id = comorbidities.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));
create policy medications_site on medications for all
  using (exists (
    select 1 from patients p where p.id = medications.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Assessments: inherit patient site
create policy assessments_site on assessments for all
  using (exists (
    select 1 from patients p where p.id = assessments.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Exercises: read all (shared library), write curator/admin
create policy exercises_read on exercises for select using (true);
create policy exercises_write on exercises for all
  using (exists (select 1 from profiles p where p.id = auth.uid() and p.role in ('curator','admin')));

-- Plans: inherit patient site
create policy plans_site on plans for all
  using (exists (
    select 1 from patients p where p.id = plans.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Plan items: inherit plan -> patient site
create policy plan_items_site on plan_items for all
  using (exists (
    select 1 from plans pl
    join patients p on p.id = pl.patient_id
    where pl.id = plan_items.plan_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Sessions: inherit patient site
create policy sessions_site on sessions for all
  using (exists (
    select 1 from patients p where p.id = sessions.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Alert events: inherit patient site
create policy alert_events_site on alert_events for all
  using (exists (
    select 1 from patients p where p.id = alert_events.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Audit logs: admin/curator read; service role writes
create policy audit_logs_admin on audit_logs for all
  using (exists (select 1 from profiles p where p.id = auth.uid() and p.role in ('admin','curator')));
