-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: program operator and PCR chosen for a (Product LCA) project
--
--   project.operator_id  → program_operator.id   (e.g. 'ibu')
--   project.pcr_id       → pcr_document.id       (e.g. 'ibu-part-a', 'environdec-c-pcr-003')
-- Both nullable; if a referenced row is deleted the choice is cleared.
-- Needs supabase/migrations/20261216_pcr_library.sql (program_operator, pcr_document).
--
-- Row Level Security: unchanged. The "own rows" policy on public.project
-- (20261210_rls_own_rows.sql, FOR ALL, user_id = auth.uid()) and the table-level UPDATE grant
-- cover the new columns. The foreign keys only need the referenced rows to exist; they don't
-- give users any access to program_operator / pcr_document beyond the existing read policy.
--
-- Safe to run more than once.
-- ════════════════════════════════════════════════════════════════════

alter table public.project
  add column if not exists operator_id text references public.program_operator(id) on delete set null,
  add column if not exists pcr_id      text references public.pcr_document(id)     on delete set null;

create index if not exists project_pcr_id_idx on public.project(pcr_id);

-- CHECK (optional): expect 2 rows, both nullable
--   select column_name, data_type, is_nullable from information_schema.columns
--   where table_schema = 'public' and table_name = 'project' and column_name in ('operator_id','pcr_id');
