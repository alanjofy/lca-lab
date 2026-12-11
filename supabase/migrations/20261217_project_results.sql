-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: stored project status and result summary
--
--   calculated_at  when the BOM was last calculated successfully
--   calc_summary   summary of that calculation (not the per-line results):
--                  {gwp_a1a3, gwp_a1c4, gwp_d (kg CO2-eq), gwp_per_m2 (buildings with a floor
--                   area), lines_total, lines_included, lines_excluded, excluded_epds,
--                   en15804_versions, calc_version}
--   status         'draft' | 'calculated' | 'in_verification' | 'published'
--                  The app sets 'calculated' after a calculation and 'draft' again when the BOM
--                  changes (calc_summary is kept, so the app shows "Out of date").
--                  'in_verification' and 'published' are not set by the app yet.
--
-- Row Level Security: unchanged. The "own rows" policy on public.project
-- (20261210_rls_own_rows.sql) is FOR ALL with USING / WITH CHECK (user_id = auth.uid()), and
-- authenticated has a table-level UPDATE grant, so users can read and update these columns on
-- their own projects only. No column-level grants exist that would need extending.
--
-- Safe to run more than once.
-- ════════════════════════════════════════════════════════════════════

alter table public.project
  add column if not exists calculated_at timestamptz,
  add column if not exists calc_summary  jsonb,
  add column if not exists status        text not null default 'draft'
    check (status in ('draft','calculated','in_verification','published'));

-- CHECKS (optional, after the migration):
--   1. Columns (expect 3 rows, status NOT NULL with default 'draft'):
--        select column_name, data_type, is_nullable, column_default from information_schema.columns
--        where table_schema = 'public' and table_name = 'project'
--          and column_name in ('calculated_at','calc_summary','status');
--   2. Policy unchanged (expect one "own rows" policy, cmd ALL, roles {authenticated}):
--        select policyname, cmd, roles, qual, with_check from pg_policies where tablename = 'project';
--   3. Signed-in users may update the new columns (expect true, true, true; RLS still limits it to own rows):
--        select has_column_privilege('authenticated','public.project','status','UPDATE'),
--               has_column_privilege('authenticated','public.project','calculated_at','UPDATE'),
--               has_column_privilege('authenticated','public.project','calc_summary','UPDATE');
