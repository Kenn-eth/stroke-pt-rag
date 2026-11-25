-- Migration 0002: Cases table (case-first model)
--
-- The PT opens a patient case (complaints, history, vitals, assessments),
-- the system computes recovery phase and risk flags, and then the PT asks
-- focused questions scoped to that open case.
--
-- Supabase CLI: `supabase migration new 0002_cases` then `supabase db push`

create table cases (
  id uuid primary key default gen_random_uuid(),
  patient_id uuid not null references patients(id) on delete cascade,
  created_by uuid references profiles(id),
  status text not null default 'open' check (status in ('open','closed','archived')),
  phase text check (phase in ('acute','early_subacute','late_subacute','chronic')),
  risk_flags jsonb default '[]',   -- computed by deterministic engine (Phase 2)
  complaints text,
  history jsonb default '{}',
  vitals jsonb default '{}',
  home_environment jsonb default '{}',
  caregiver_availability text check (caregiver_availability in ('none','part_time','full_time','unknown')),
  opened_at timestamptz default now(),
  closed_at timestamptz
);

create index cases_patient_idx on cases (patient_id, status);
create index cases_status_idx on cases (status);

-- RLS
alter table cases enable row level security;

create policy cases_site on cases for all
  using (exists (
    select 1 from patients p
    where p.id = cases.patient_id
    and p.site_id = coalesce((select site_id from profiles where id = auth.uid()), '00000000-0000-0000-0000-000000000000')
  ));

-- Audit trigger: log case opens/closes
create or replace function audit_case_change()
returns trigger language plpgsql as $$
begin
  insert into audit_logs (actor_id, action, entity, entity_id, payload_hash, created_at)
  values (
    NEW.created_by,
    case when TG_OP = 'INSERT' then 'open_case' when TG_OP = 'UPDATE' then 'update_case' else 'close_case' end,
    'case',
    NEW.id,
    encode(digest(NEW::text, 'sha256'), 'hex'),
    now()
  );
  return NEW;
end;
$$;

create trigger case_audit_trigger
after insert or update on cases
for each row execute function audit_case_change();
