-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: PCR knowledge layer
--
--   program_operator  EPD programme operators (IBU, EPD International, ...)
--   pcr_document      PCRs: 'core' (EN 15804+A2 itself, and an operator's core PCR
--                     such as EPD International PCR 2019:14), 'part_a', 'part_b', 'c_pcr'.
--                     parent_id: Part B -> Part A, c-PCR -> core PCR, Part A / core PCR -> EN 15804.
--                     operator_id is null for a standard (EN 15804+A2).
--   pcr_scope         Which product categories a PCR covers: ILIKE patterns matched against
--                     process.category_l1 and process.category_l2 (e.g. '%Beton%').
--   pcr_requirement   Module / indicator / rule requirements of a PCR.
-- Every row carries source_url and checked_at (where the facts were verified, and when).
--
-- Seed data: supabase/seed/20261216_pcr_seed.sql (run after this file).
--
-- Row Level Security: everyone (anon and signed-in users) can read; nobody but the
-- service role / SQL editor can insert, update or delete.
--
-- Safe to run more than once. Runs in one transaction.
-- ════════════════════════════════════════════════════════════════════

begin;

create table if not exists public.program_operator (
  id                 text primary key,              -- short slug, e.g. 'ibu'
  name               text not null,
  short_name         text,
  country            text,
  website            text,
  ecoplatform_member boolean,
  notes              text,
  source_url         text,
  checked_at         date
);

create table if not exists public.pcr_document (
  id              text primary key,                 -- slug, e.g. 'ibu-part-a'
  operator_id     text references public.program_operator(id) on delete restrict,
  code            text,
  title           text not null,
  kind            text not null check (kind in ('core','part_a','part_b','c_pcr')),
  parent_id       text references public.pcr_document(id) on delete set null,
  version         text,
  valid_from      date,
  valid_until     date,
  status          text check (status in ('valid','superseded','draft')),
  en15804_version text check (en15804_version in ('A1','A2')),
  url             text,
  notes           text,
  source_url      text,
  checked_at      date,
  check (parent_id is null or parent_id <> id)
);

create table if not exists public.pcr_scope (
  id               bigint generated always as identity primary key,
  pcr_id           text not null references public.pcr_document(id) on delete cascade,
  category_pattern text not null,                   -- ILIKE pattern on category_l1 / category_l2
  source_url       text,
  checked_at       date,
  unique (pcr_id, category_pattern)
);

create table if not exists public.pcr_requirement (
  id         bigint generated always as identity primary key,
  pcr_id     text not null references public.pcr_document(id) on delete cascade,
  kind       text not null check (kind in ('module','indicator','rule')),
  code       text not null,                         -- 'A1-A3', 'GWP-total', 'cut-off', ...
  level      text not null check (level in ('mandatory','optional','not_allowed')),
  note       text,
  source_url text,
  checked_at date,
  unique (pcr_id, kind, code)
);

create index if not exists pcr_document_operator_idx on public.pcr_document(operator_id);
create index if not exists pcr_document_parent_idx   on public.pcr_document(parent_id);
create index if not exists pcr_scope_pcr_idx         on public.pcr_scope(pcr_id);
create index if not exists pcr_requirement_pcr_idx   on public.pcr_requirement(pcr_id);

-- Read-only for everyone except the service role
do $$
declare t text;
begin
  foreach t in array array['program_operator','pcr_document','pcr_scope','pcr_requirement'] loop
    execute format('alter table public.%I enable row level security', t);
    execute format('drop policy if exists "read for everyone" on public.%I', t);
    execute format('create policy "read for everyone" on public.%I for select to anon, authenticated using (true)', t);
    execute format('revoke insert, update, delete, truncate on public.%I from anon, authenticated', t);
    execute format('grant select on public.%I to anon, authenticated', t);
  end loop;
end $$;

commit;

-- CHECKS (optional, after the migration):
--   select relname, relrowsecurity from pg_class
--   where relname in ('program_operator','pcr_document','pcr_scope','pcr_requirement');      -- all true
--   select tablename, policyname, cmd, roles from pg_policies
--   where tablename in ('program_operator','pcr_document','pcr_scope','pcr_requirement');    -- one SELECT policy each
