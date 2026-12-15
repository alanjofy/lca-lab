-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: per-EPD values for the data plausibility check (Knowledge → Data quality)
--
-- Rebuilds the two views from 20261221_process_coverage.sql with five more A1-A3 columns
-- (A1-A3 value, or A1 + A2 + A3 when the EPD has no A1-A3 value; per declared unit):
--   adpe_a1a3           ADPE  (ADP minerals & metals, kg Sb eq)
--   adpf_a1a3           ADPF  (ADP fossil, MJ)
--   gwp_fossil_a1a3     GWP-fossil   (kg CO2 eq)
--   gwp_biogenic_a1a3   GWP-biogenic (kg CO2 eq)
--   gwp_luluc_a1a3      GWP-luluc    (kg CO2 eq)
-- public.process_with_coverage exposes them next to every column of public.process.
--
-- The rules themselves (ADPE > 0.01 kg Sb eq/kg, GWP per kg by material family, GWP-total vs.
-- fossil + biogenic + luluc, recycled content > 150 %, mass per declared unit) run in the app,
-- on these columns: the Data quality page reads one row per EPD, never the impact rows.
--
-- Includes everything in 20261221_process_coverage.sql, so it works whether or not that one has run.
-- Safe to run more than once. Refresh after imports (the reimport script does this after --apply):
--   select public.refresh_process_coverage();
-- ════════════════════════════════════════════════════════════════════

begin;

drop view if exists public.process_with_coverage;
drop materialized view if exists public.process_coverage_mv;

create materialized view public.process_coverage_mv as
with r as (
  select process_uuid, canonical_code, code_match, module, value
  from public.impact_canonical
  where value is not null
    and canonical_code is not null
    and (   (canonical_code in ('GWP-total','GWP-fossil','GWP-biogenic','GWP-luluc','ODP','AP','EP-freshwater',
                                'EP-marine','EP-terrestrial','POCP','ADPE','ADPF','WDP','GWP-GHG','SM')
             and module in ('A1-A3','A1','A2','A3'))
         or (canonical_code = 'GWP-total' and module in ('C1','C2','C3','C4','D')))
)
select
  process_uuid as uuid,
  coalesce(max(value) filter (where canonical_code = 'SM' and module = 'A1-A3'),
           sum(value) filter (where canonical_code = 'SM' and module in ('A1','A2','A3')))           as sm_a1a3,
  coalesce(max(value) filter (where canonical_code = 'GWP-total' and module = 'A1-A3'),
           sum(value) filter (where canonical_code = 'GWP-total' and module in ('A1','A2','A3')))    as gwp_a1a3,
  coalesce(bool_or(code_match = 'a1_legacy') filter (where canonical_code = 'GWP-total'
                                                       and module in ('A1-A3','A1','A2','A3')), false) as gwp_from_a1,
  count(distinct canonical_code) filter (where canonical_code in ('GWP-total','GWP-fossil','GWP-biogenic','GWP-luluc',
                                           'ODP','AP','EP-freshwater','EP-marine','EP-terrestrial','POCP','ADPE','ADPF','WDP')
                                         and module in ('A1-A3','A1','A2','A3')
                                         and code_match is distinct from 'a1_legacy')                as core_a1a3_count,
  count(distinct module) filter (where canonical_code = 'GWP-total' and module in ('C1','C2','C3','C4')) as c_modules,
  coalesce(bool_or(true) filter (where canonical_code = 'GWP-total' and module = 'D'), false)         as has_d,
  coalesce(bool_or(true) filter (where canonical_code = 'GWP-GHG' and module in ('A1-A3','A1')), false) as has_gwp_ghg,
  -- plausibility check
  coalesce(max(value) filter (where canonical_code = 'ADPE' and module = 'A1-A3'),
           sum(value) filter (where canonical_code = 'ADPE' and module in ('A1','A2','A3')))         as adpe_a1a3,
  coalesce(max(value) filter (where canonical_code = 'ADPF' and module = 'A1-A3'),
           sum(value) filter (where canonical_code = 'ADPF' and module in ('A1','A2','A3')))         as adpf_a1a3,
  coalesce(max(value) filter (where canonical_code = 'GWP-fossil' and module = 'A1-A3'),
           sum(value) filter (where canonical_code = 'GWP-fossil' and module in ('A1','A2','A3')))   as gwp_fossil_a1a3,
  coalesce(max(value) filter (where canonical_code = 'GWP-biogenic' and module = 'A1-A3'),
           sum(value) filter (where canonical_code = 'GWP-biogenic' and module in ('A1','A2','A3'))) as gwp_biogenic_a1a3,
  coalesce(max(value) filter (where canonical_code = 'GWP-luluc' and module = 'A1-A3'),
           sum(value) filter (where canonical_code = 'GWP-luluc' and module in ('A1','A2','A3')))    as gwp_luluc_a1a3
from r
group by process_uuid;

create unique index process_coverage_mv_uuid_idx on public.process_coverage_mv (uuid);

create view public.process_with_coverage
with (security_invoker = true) as
select p.*,
       c.sm_a1a3,
       c.gwp_a1a3,
       coalesce(c.gwp_from_a1, false)                                                    as gwp_from_a1,
       case when c.sm_a1a3 is not null and p.mass_per_unit > 0
            then c.sm_a1a3 / p.mass_per_unit * 100 end                                   as recycled_pct,
       case when c.gwp_a1a3 is not null and p.mass_per_unit > 0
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

-- Refresh after imports; only the service role may call it
create or replace function public.refresh_process_coverage()
returns void language sql security definer set search_path = public as
$$ refresh materialized view public.process_coverage_mv $$;
revoke all on function public.refresh_process_coverage() from public, anon, authenticated;
grant execute on function public.refresh_process_coverage() to service_role;

grant select on public.process_coverage_mv, public.process_with_coverage to anon, authenticated;

commit;

-- CHECKS (optional, after the migration):
--   1. Columns filled:
--        select count(*) filter (where adpe_a1a3 is not null) as with_adpe,
--               count(*) filter (where adpf_a1a3 is not null) as with_adpf,
--               count(*) filter (where gwp_fossil_a1a3 is not null) as with_gwp_fossil
--        from public.process_with_coverage;
--   2. ADPE above 0.01 kg Sb eq per kg (the three PregyMetal EPDs excluded in 20261222_exclude_pregymetal.sql
--      should be among them):
--        select name_en, adpe_a1a3 / mass_per_unit as adpe_per_kg, adpf_a1a3 / mass_per_unit as adpf_per_kg, excluded
--        from public.process_with_coverage
--        where mass_per_unit > 0 and adpe_a1a3 / mass_per_unit > 0.01
--        order by 2 desc limit 20;
