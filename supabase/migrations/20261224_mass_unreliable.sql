-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: process.mass_unreliable (Knowledge → Data quality → "Mark mass unreliable")
--
-- 1. New column public.process.mass_unreliable boolean not null default false.
--    true = the stored mass_per_unit is known to be wrong. The app then treats the mass as
--    missing: no kg conversion in the BOM, no recycled content estimate, no GWP per kg, no
--    mass-based plausibility rules, and shows a "Mass unreliable" badge with the stored value
--    in the tooltip. mass_per_unit itself is kept as it is (the source value).
--    Set it per EPD with the SQL the Data quality page prepares:
--      update public.process set mass_unreliable = true where uuid::text = '<uuid>';
--    scripts/reimport_oekobaudat.py never writes this column (--metadata may still update
--    mass_per_unit from OEKOBAUDAT; the flag stays until it is cleared by hand).
--
-- 2. Rebuilds the view public.process_with_coverage (from 20261222_process_plausibility.sql;
--    p.* has to be expanded again to include the new column):
--      recycled_pct  null when the mass is unreliable, and null when SM / mass is above 150 %
--                    (the estimate is meaningless there; the app shows "n/a")
--      gwp_per_kg    null when the mass is unreliable
--    The materialized view public.process_coverage_mv is unchanged and not rebuilt.
--
-- Needs 20261221_process_coverage.sql and 20261222_process_plausibility.sql (both live).
-- Safe to run more than once.
-- ════════════════════════════════════════════════════════════════════

begin;

alter table public.process
  add column if not exists mass_unreliable boolean not null default false;

comment on column public.process.mass_unreliable is
  'true = mass_per_unit is known to be wrong; the app treats the mass as missing. Set by hand (Data quality page), never cleared by the reimport script.';

drop view if exists public.process_with_coverage;

create view public.process_with_coverage
with (security_invoker = true) as
select p.*,
       c.sm_a1a3,
       c.gwp_a1a3,
       coalesce(c.gwp_from_a1, false)                                                    as gwp_from_a1,
       case when c.sm_a1a3 is not null and p.mass_per_unit > 0 and not p.mass_unreliable
             and c.sm_a1a3 / p.mass_per_unit * 100 <= 150
            then c.sm_a1a3 / p.mass_per_unit * 100 end                                   as recycled_pct,
       case when c.gwp_a1a3 is not null and p.mass_per_unit > 0 and not p.mass_unreliable
            then c.gwp_a1a3 / p.mass_per_unit end                                        as gwp_per_kg,
       coalesce(c.core_a1a3_count, 0) = 13                                               as core_a2_complete,
       coalesce(c.c_modules, 0) = 4 and coalesce(c.has_d, false)                         as has_c_d,
       coalesce(c.has_gwp_ghg, false)                                                    as has_gwp_ghg,
       c.adpe_a1a3,
       c.adpf_a1a3,
       c.gwp_fossil_a1a3,
       c.gwp_biogenic_a1a3,
       c.gwp_luluc_a1a3
from public.process p
left join public.process_coverage_mv c on c.uuid = p.uuid;

grant select on public.process_with_coverage to anon, authenticated;

commit;

-- CHECKS (optional, after the migration):
--   1. Column there, nothing flagged yet:
--        select count(*) filter (where mass_unreliable) as flagged, count(*) as total from public.process;
--   2. No recycled content above 150 % any more:
--        select count(*) from public.process_with_coverage where recycled_pct > 150;   -- expect 0
--   3. After marking an EPD: recycled_pct and gwp_per_kg are null, mass_per_unit unchanged:
--        select uuid, mass_per_unit, mass_unreliable, recycled_pct, gwp_per_kg
--        from public.process_with_coverage where mass_unreliable;
