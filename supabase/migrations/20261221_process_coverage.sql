-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: recycled content estimate and data completeness per EPD
--
-- The REST API has aggregate functions switched off (PGRST123), so per-EPD figures can't be
-- computed with a query from the app. This migration precomputes them:
--
--   process_coverage_mv     materialized view, one row per process that has impact rows:
--     sm_a1a3          SM ("use of secondary material", kg) in A1-A3, or A1 + A2 + A3 when the
--                      EPD has no A1-A3 value
--     gwp_a1a3         GWP-total in A1-A3 (or A1 + A2 + A3); for EN 15804+A1 EPDs their GWP
--                      (indicator_code_map 'a1_legacy'), flagged by gwp_from_a1
--     core_a1a3_count  how many of the 13 EN 15804+A2 core indicators have a value in A1-A3 (or
--                      in A1/A2/A3); A1 "GWP" does not count as GWP-total here
--     c_modules        how many of C1, C2, C3, C4 have a GWP-total value (A1 GWP counts)
--     has_d            module D has a GWP-total value (A1 GWP counts)
--     has_gwp_ghg      GWP-GHG has a value in A1-A3 (or A1)
--
--   process_with_coverage   view: every column of public.process plus
--     sm_a1a3, gwp_a1a3, gwp_from_a1,
--     recycled_pct      sm_a1a3 / mass_per_unit * 100 (null without SM or without a mass > 0).
--                       An estimate from the secondary material input, not a certified recycled
--                       content claim (ISO 14021); can exceed 100.
--     gwp_per_kg        gwp_a1a3 / mass_per_unit (null without a mass > 0)
--     core_a2_complete  all 13 core indicators in A1-A3
--     has_c_d           C1-C4 and D all present
--     has_gwp_ghg
--   The app reads this view for the EPD database, the EPD picker, the product page, Compare
--   and the Dashboard ("Data coverage"). Before this migration it computes the badges for the
--   EPDs on screen itself and the filters are not available.
--
-- Refresh after imports (the reimport script calls refresh_process_coverage() after --apply):
--   select public.refresh_process_coverage();
--
-- Access: read-only for anon and authenticated, like process / impact. The view uses
-- security_invoker, so the caller's rights on public.process apply.
--
-- Safe to run more than once (drops and recreates the two views and the function).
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
  coalesce(bool_or(true) filter (where canonical_code = 'GWP-GHG' and module in ('A1-A3','A1')), false) as has_gwp_ghg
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
       coalesce(c.has_gwp_ghg, false)                                                    as has_gwp_ghg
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
--   1. Counts shown on the Dashboard:
--        select count(*) as products,
--               count(*) filter (where core_a2_complete) as a2_core_complete,
--               count(*) filter (where has_c_d)          as with_c_d,
--               count(*) filter (where has_gwp_ghg)      as with_gwp_ghg,
--               count(*) filter (where recycled_pct > 0) as with_recycled_content
--        from public.process_with_coverage;
--   2. Highest recycled content among aluminium sheets:
--        select name_en, round(recycled_pct) as rc, round(gwp_per_kg::numeric, 2) as gwp_kg
--        from public.process_with_coverage where name_en ilike '%aluminium%sheet%'
--        order by recycled_pct desc nulls last limit 10;
