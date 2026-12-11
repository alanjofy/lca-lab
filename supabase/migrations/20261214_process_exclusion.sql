-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: exclusion flag for EPDs with errors in the source data
--
-- process.excluded = true hides an EPD from search and the BOM EPD picker by
-- default (a "Show excluded" checkbox brings it back), shows a red banner on its
-- product page, and adds a warning to project results when a BOM line uses it.
-- The EPD's data is not changed.
--
-- The two EPDs found by name (FROLLA concrete, PU insulation board 0.12 kg/m²)
-- each had exactly one match in the database on 2026-12-11.
--
-- Safe to run more than once. Runs in one transaction.
-- ════════════════════════════════════════════════════════════════════

begin;

alter table public.process
  add column if not exists excluded boolean not null default false,
  add column if not exists exclusion_reason text;

update public.process as p
set excluded = true, exclusion_reason = v.reason
from (values
  ('988bb7c3-0a15-4626-a6c0-0883d4ff33dd', 'Declared unit 0.000001 kg in the source data'),                   -- Refrigerant R410a
  ('54a44d9f-f79d-4470-8e09-c31d9774a2c1', 'GWP 41,670 kg CO2-eq/kg, implausible'),                          -- EMERUS aluminium profile (raw)
  ('68dc03ba-e55a-4738-9601-67732f3580e0', 'GWP 16,470 kg CO2-eq/kg, implausible'),                          -- EMERUS aluminium profile (powder-coated)
  ('eddac830-8f5d-4ae9-a0e6-97a3d34af313', 'GWP 13,180 kg CO2-eq/kg, implausible'),                          -- EMERUS aluminium profile (anodized)
  ('412a1c46-5252-468e-bc8b-a8cb8528400e', 'GWP 542 kg CO2-eq/kg, implausible'),                             -- Viega Sanpress Inox LF press connector
  ('10159881-88fb-4ca6-9cc3-73bd00e640cd', 'Mass 0.017 kg/m2 in the source data'),                           -- Pulastic Multifunctional Sports Floor
  ('76c44e98-da73-4111-b5d7-80a5c8617e03', 'GWP 195 kg CO2-eq/kg, implausible for concrete'),                -- C35/45 SCC D20 CAM5 Concrete (FROLLA' S.r.l.)
  ('effab26e-e78e-4f7c-bec9-c3101b39d245', 'Mass 0.12 kg/m2 in the source data, implausible for a PU board') -- PU thermal insulation boards with 50 µm aluminium facing
) as v(uuid, reason)
where p.uuid::text = v.uuid;   -- ::text works whether process.uuid is text or uuid

commit;

-- CHECK (optional, run after the migration): expect 8 rows
--   select uuid, name_en, exclusion_reason from public.process where excluded order by name_en;
