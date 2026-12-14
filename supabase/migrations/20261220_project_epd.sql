-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: EPD projects and the EPD draft
--
--   project.kind       'epd' for a Product LCA project that is (or will be) an EPD;
--                      null (or 'lca') for every other project. Set by "+ New → EPD" and by the
--                      "Create EPD draft" button on a Product LCA project.
--   project.epd_draft  the editable EPD draft (JSON), written by the EPD draft page:
--                      {v, general:{manufacturer, manufacturer_uuid, product_name, declared_unit,
--                       functional_unit, rsl, production_site, en15804_version, issue_date},
--                       product:{description, application, tech:[{property, value, unit}]},
--                       lca:{cutoff, allocation, data_quality}, rule_ticks:{"<kind>|<code>": true},
--                       ready_at, updated_at}
--                      Program operator / PCR (project.operator_id / pcr_id), the composition,
--                      system boundary, data sources and results are not copied into it: the page
--                      builds them from the project, its BOM and the calculation.
--
-- "Ready for verification" uses the existing project.status value 'in_verification'
-- (20261217_project_results.sql). 'published' stays unset by the app.
--
-- Row Level Security: unchanged. The "own rows" policy on public.project
-- (20261210_rls_own_rows.sql, FOR ALL, user_id = auth.uid()) and the table-level UPDATE grant
-- cover the new columns.
--
-- Safe to run more than once.
-- ════════════════════════════════════════════════════════════════════

alter table public.project
  add column if not exists kind      text,
  add column if not exists epd_draft jsonb;

alter table public.project drop constraint if exists project_kind_check;
alter table public.project add constraint project_kind_check check (kind is null or kind in ('lca','epd'));

-- CHECK (optional): expect 2 rows, both nullable
--   select column_name, data_type, is_nullable from information_schema.columns
--   where table_schema = 'public' and table_name = 'project' and column_name in ('kind','epd_draft');
