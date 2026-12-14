-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: the category of the declared product of a (Product LCA) project
--
--   project.product_category_l1 / product_category_l2  same values as process.category_l1 / _l2
--   (ÖKOBAUDAT categories). Used to recommend PCRs for the product itself, not for its materials.
-- Both nullable, free text (no foreign key: categories are not a table).
--
-- Row Level Security: unchanged. The "own rows" policy on public.project
-- (20261210_rls_own_rows.sql, FOR ALL, user_id = auth.uid()) and the table-level UPDATE grant
-- cover the new columns.
--
-- Safe to run more than once.
-- ════════════════════════════════════════════════════════════════════

alter table public.project
  add column if not exists product_category_l1 text,
  add column if not exists product_category_l2 text;

-- CHECK (optional): expect 2 rows, both nullable
--   select column_name, data_type, is_nullable from information_schema.columns
--   where table_schema = 'public' and table_name = 'project'
--     and column_name in ('product_category_l1','product_category_l2');
