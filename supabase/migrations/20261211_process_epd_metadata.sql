-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: EPD metadata columns on process
-- Needed by scripts/reimport_oekobaudat.py, which fills them from the
-- ÖKOBAUDAT soda4LCA API. Run this BEFORE running that script with --apply.
-- Only adds nullable columns; existing data and the app are unaffected.
-- (declared_unit, mass_per_unit and valid_until already exist.)
-- ════════════════════════════════════════════════════════════════════

alter table public.process add column if not exists en15804_version text
  check (en15804_version in ('A1','A2'));
alter table public.process add column if not exists epd_type        text;   -- e.g. 'specific dataset', 'average dataset'
alter table public.process add column if not exists publisher       text;   -- EPD programme operator
alter table public.process add column if not exists registration_no text;   -- EPD registration number
