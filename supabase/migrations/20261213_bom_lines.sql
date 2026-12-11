-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: BOM lines for Building LCA and Product LCA projects
--
-- Reuses the existing tables:
--   project_assembly  one "BOM" assembly per project (created by the app)
--   assembly_item     one row per BOM line
--
-- assembly_item already has quantity, unit, lifespan_yr, process_uuid, notes.
-- A BOM line also needs a description and a stable order, it must be possible
-- to save a line before an EPD has been picked (process_uuid empty), and
-- quantities need more than float4 precision.
--
-- Row Level Security: unchanged. assembly_item is already covered by the
-- "via own project" policy from 20261210_rls_own_rows.sql (line → assembly →
-- project.user_id = auth.uid()), so BOM lines follow the same rules as projects.
--
-- Safe to run more than once. Runs in one transaction.
-- ════════════════════════════════════════════════════════════════════

begin;

alter table public.assembly_item
  add column if not exists description text,
  add column if not exists position    integer;

-- Lines can be saved before an EPD is matched
alter table public.assembly_item alter column process_uuid drop not null;

-- quantity and lifespan_yr are "real" (~7 significant digits: 12345.678 m² would be stored
-- as 12345.68). Widen to double precision; existing values are kept.
alter table public.assembly_item
  alter column quantity    type double precision,
  alter column lifespan_yr type double precision;

-- Old rows: give them an order so they sort stably
update public.assembly_item set position = id where position is null;

create index if not exists assembly_item_assembly_id_idx  on public.assembly_item(assembly_id, position);
create index if not exists project_assembly_project_id_idx on public.project_assembly(project_id);

commit;

-- CHECKS (optional, run after the migration):
--   1. New columns exist and process_uuid is nullable (expect description/position present, is_nullable = YES):
--        select column_name, data_type, is_nullable from information_schema.columns
--        where table_schema = 'public' and table_name = 'assembly_item' order by ordinal_position;
--   2. RLS is still on and the policies are in place (expect rowsecurity = true and a "via own project" policy on both):
--        select relname, relrowsecurity from pg_class where relname in ('project','project_assembly','assembly_item');
--        select tablename, policyname, cmd from pg_policies where tablename in ('project','project_assembly','assembly_item');
