-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: canonical EN 15804+A2 indicators
--
-- impact.indicator_code holds 46 different codes, because the importer
-- derived codes from the EPD XML text (e.g. 'user', 'Benutzer' and 'WDP'
-- are all water deprivation). This migration adds:
--
--   indicator_canonical  the EN 15804+A2 indicator list (one row per indicator)
--   indicator_code_map   all 46 impact.indicator_code values -> canonical code
--   impact_canonical     view: impact rows with their canonical code
--
-- Safe to run at any time: it only adds tables and a view; it changes no
-- existing data and the app doesn't depend on it yet. Re-runnable.
--
-- Mapping checked against the data (Dec 2026, 257,263 impact rows):
--   * no product has two source codes that map to the same canonical
--     indicator for the same module, so summing via the map can't double-count;
--   * 'GWP' and 'EP' come only from 2 EN 15804+A1 datasets (EP in kg PO4 eq);
--     the same 2 datasets also report AP in kg SO2 eq and POCP in kg ethene eq
--     under the codes 'AP'/'POCP' (A1 characterisation). Filter on
--     process.en15804_version = 'A2' when comparing across products.
-- ════════════════════════════════════════════════════════════════════

begin;

-- ── 1. EN 15804+A2 indicators ────────────────────────────────────────
create table if not exists public.indicator_canonical (
  code            text primary key,      -- code used in this app
  en15804_abbrev  text not null,         -- abbreviation as printed in EN 15804+A2
  name            text not null,
  unit            text not null,         -- EN 15804+A2 reference unit
  category        text not null check (category in
                    ('core','additional','resource_use','waste','output_flow','other')),
  in_en15804_a2   boolean not null default true,
  sort_order      int not null
);

insert into public.indicator_canonical (code, en15804_abbrev, name, unit, category, in_en15804_a2, sort_order) values
  -- Core environmental impact indicators
  ('GWP-total',      'GWP-total',           'Climate change – total',                                   'kg CO2 eq',              'core',         true, 10),
  ('GWP-fossil',     'GWP-fossil',          'Climate change – fossil',                                  'kg CO2 eq',              'core',         true, 11),
  ('GWP-biogenic',   'GWP-biogenic',        'Climate change – biogenic',                                'kg CO2 eq',              'core',         true, 12),
  ('GWP-luluc',      'GWP-luluc',           'Climate change – land use and land use change',            'kg CO2 eq',              'core',         true, 13),
  ('ODP',            'ODP',                 'Depletion potential of the stratospheric ozone layer',     'kg CFC11 eq',            'core',         true, 20),
  ('AP',             'AP',                  'Acidification potential, accumulated exceedance',          'mol H+ eq',              'core',         true, 30),
  ('EP-freshwater',  'EP-freshwater',       'Eutrophication potential – freshwater',                    'kg P eq',                'core',         true, 40),
  ('EP-marine',      'EP-marine',           'Eutrophication potential – marine',                        'kg N eq',                'core',         true, 41),
  ('EP-terrestrial', 'EP-terrestrial',      'Eutrophication potential – terrestrial',                   'mol N eq',               'core',         true, 42),
  ('POCP',           'POCP',                'Formation potential of tropospheric ozone',                'kg NMVOC eq',            'core',         true, 50),
  ('ADPE',           'ADP-minerals&metals', 'Abiotic depletion potential – minerals and metals',        'kg Sb eq',               'core',         true, 60),
  ('ADPF',           'ADP-fossil',          'Abiotic depletion potential – fossil resources',           'MJ, net calorific value','core',         true, 61),
  ('WDP',            'WDP',                 'Water (user) deprivation potential',                       'm3 world eq deprived',   'core',         true, 70),
  -- Additional environmental impact indicators
  ('PM',             'PM',                  'Potential incidence of disease due to PM emissions',       'disease incidence',      'additional',   true, 100),
  ('IRP',            'IRP',                 'Potential human exposure efficiency relative to U235',     'kBq U235 eq',            'additional',   true, 110),
  ('ETP-fw',         'ETP-fw',              'Potential comparative toxic unit for ecosystems',          'CTUe',                   'additional',   true, 120),
  ('HTP-c',          'HTP-c',               'Potential comparative toxic unit for humans – cancer',     'CTUh',                   'additional',   true, 130),
  ('HTP-nc',         'HTP-nc',              'Potential comparative toxic unit for humans – non-cancer', 'CTUh',                   'additional',   true, 131),
  ('SQP',            'SQP',                 'Potential soil quality index',                             'dimensionless',          'additional',   true, 140),
  -- Resource use
  ('PERE',           'PERE',                'Renewable primary energy excl. raw materials',             'MJ, net calorific value','resource_use', true, 200),
  ('PERM',           'PERM',                'Renewable primary energy used as raw materials',           'MJ, net calorific value','resource_use', true, 201),
  ('PERT',           'PERT',                'Total renewable primary energy',                           'MJ, net calorific value','resource_use', true, 202),
  ('PENRE',          'PENRE',               'Non-renewable primary energy excl. raw materials',         'MJ, net calorific value','resource_use', true, 203),
  ('PENRM',          'PENRM',               'Non-renewable primary energy used as raw materials',       'MJ, net calorific value','resource_use', true, 204),
  ('PENRT',          'PENRT',               'Total non-renewable primary energy',                       'MJ, net calorific value','resource_use', true, 205),
  ('SM',             'SM',                  'Use of secondary material',                                'kg',                     'resource_use', true, 210),
  ('RSF',            'RSF',                 'Use of renewable secondary fuels',                         'MJ, net calorific value','resource_use', true, 211),
  ('NRSF',           'NRSF',                'Use of non-renewable secondary fuels',                     'MJ, net calorific value','resource_use', true, 212),
  ('FW',             'FW',                  'Net use of fresh water',                                   'm3',                     'resource_use', true, 220),
  -- Waste categories
  ('HWD',            'HWD',                 'Hazardous waste disposed',                                 'kg',                     'waste',        true, 300),
  ('NHWD',           'NHWD',                'Non-hazardous waste disposed',                             'kg',                     'waste',        true, 301),
  ('RWD',            'RWD',                 'Radioactive waste disposed',                               'kg',                     'waste',        true, 302),
  -- Output flows
  ('CRU',            'CRU',                 'Components for re-use',                                    'kg',                     'output_flow',  true, 400),
  ('MFR',            'MFR',                 'Materials for recycling',                                  'kg',                     'output_flow',  true, 401),
  ('MER',            'MER',                 'Materials for energy recovery',                            'kg',                     'output_flow',  true, 402),
  ('EEE',            'EEE',                 'Exported electrical energy',                               'MJ',                     'output_flow',  true, 403),
  ('EET',            'EET',                 'Exported thermal energy',                                  'MJ',                     'output_flow',  true, 404),
  -- Not defined by EN 15804+A2, kept separate so it is never mixed into GWP-total/-fossil
  ('GWP-GHG',        'GWP-GHG',             'Global warming potential excl. biogenic carbon emissions and uptake (programme-specific, e.g. IBU)',
                                                                                                         'kg CO2 eq',              'other',        false, 500)
on conflict (code) do update set
  en15804_abbrev = excluded.en15804_abbrev, name = excluded.name, unit = excluded.unit,
  category = excluded.category, in_en15804_a2 = excluded.in_en15804_a2, sort_order = excluded.sort_order;

-- ── 2. Source code -> canonical code (all 46 impact.indicator_code values) ─
-- match:
--   exact            source code is already the canonical code
--   alias            same EN 15804+A2 indicator under another name
--   a1_legacy        EN 15804+A1 indicator; nearest A2 indicator, NOT directly comparable
--   no_a2_equivalent EN 15804+A1 indicator with no A2 counterpart (canonical_code is null)
create table if not exists public.indicator_code_map (
  source_code     text primary key,                                   -- = impact.indicator_code
  canonical_code  text references public.indicator_canonical(code),   -- null = no A2 equivalent
  match           text not null check (match in ('exact','alias','a1_legacy','no_a2_equivalent')),
  note            text
);

insert into public.indicator_code_map (source_code, canonical_code, match, note) values
  -- Core
  ('GWP-total',      'GWP-total',      'exact', null),
  ('GWP-fossil',     'GWP-fossil',     'exact', null),
  ('GWP-biogenic',   'GWP-biogenic',   'exact', null),
  ('GWP-luluc',      'GWP-luluc',      'exact', null),
  ('ODP',            'ODP',            'exact', null),
  ('AP',             'AP',             'exact', '2 EN 15804+A1 datasets report this code in kg SO2 eq'),
  ('EP-freshwater',  'EP-freshwater',  'exact', 'a few datasets label the unit kg PO4 eq'),
  ('EP-marine',      'EP-marine',      'exact', null),
  ('EP-terrestrial', 'EP-terrestrial', 'exact', null),
  ('POCP',           'POCP',           'exact', '2 EN 15804+A1 datasets report this code in kg ethene eq'),
  ('ADPE',           'ADPE',           'exact', 'ADP-minerals&metals ("Abiotic Depletion - non-fossil")'),
  ('ADPF',           'ADPF',           'exact', 'ADP-fossil'),
  ('WDP',            'WDP',            'exact', null),
  ('user',           'WDP',            'alias', '"Water (user) deprivation potential (WDP)"; code was parsed from "(user)"'),
  ('Benutzer',       'WDP',            'alias', 'German "Wasser-Entzugspotenzial (Benutzer)", unit m3 world eq; stored name says "Water use"'),
  -- Additional
  ('PM',             'PM',             'exact', null),
  ('IRP',            'IRP',            'exact', null),
  ('IR',             'IRP',            'alias', '"Human exposure efficiency relative to U235 (IR)"'),
  ('ETP-fw',         'ETP-fw',         'exact', null),
  ('HTP-c',          'HTP-c',          'exact', null),
  ('carcinogenic',   'HTP-c',          'alias', '"Comparative toxic unit for humans (carcinogenic) (HTP-c)"'),
  ('HTP-nc',         'HTP-nc',         'exact', null),
  ('noncarcinogenic','HTP-nc',         'alias', '"Comparative toxic unit for humans (noncarcinogenic) (HTP-nc)"'),
  ('SQP',            'SQP',            'exact', null),
  -- Resource use
  ('PERE',           'PERE',           'exact', null),
  ('PERM',           'PERM',           'exact', null),
  ('PERT',           'PERT',           'exact', null),
  ('PENRE',          'PENRE',          'exact', null),
  ('PENRM',          'PENRM',          'exact', null),
  ('PENRT',          'PENRT',          'exact', null),
  ('SM',             'SM',             'exact', null),
  ('RSF',            'RSF',            'exact', null),
  ('SF',             'RSF',            'alias', '"Use of renewable secondary fuels (SF)"'),
  ('NRSF',           'NRSF',           'exact', null),
  ('FW',             'FW',             'exact', 'a few rows use unit kg instead of m3'),
  -- Waste
  ('HWD',            'HWD',            'exact', null),
  ('NHWD',           'NHWD',           'exact', null),
  ('RWD',            'RWD',            'exact', null),
  -- Output flows
  ('CRU',            'CRU',            'exact', null),
  ('MFR',            'MFR',            'exact', null),
  ('MER',            'MER',            'exact', null),
  ('EEE',            'EEE',            'exact', null),
  ('EET',            'EET',            'exact', null),
  -- EN 15804+A1 legacy (2 datasets)
  ('GWP',            'GWP-total',      'a1_legacy',        'EN 15804+A1 GWP; different characterisation factors than A2 GWP-total'),
  ('EP',             null,             'no_a2_equivalent', 'EN 15804+A1 eutrophication in kg PO4 eq; A2 splits this into freshwater/marine/terrestrial'),
  -- Programme-specific
  ('Global warming potential except emissions and uptake of biogenic carbon',
                     'GWP-GHG',        'alias', 'GWP-GHG; close to but not equal to GWP-fossil + GWP-luluc')
on conflict (source_code) do update set
  canonical_code = excluded.canonical_code, match = excluded.match, note = excluded.note;

-- ── 3. View: impact rows with canonical codes ────────────────────────
-- Unmapped codes (e.g. from a future import) appear with canonical_code null.
create or replace view public.impact_canonical
with (security_invoker = true) as
select i.*,
       m.canonical_code,
       m.match        as code_match,
       c.unit         as canonical_unit,
       c.category     as indicator_category
from public.impact i
left join public.indicator_code_map  m on m.source_code = i.indicator_code
left join public.indicator_canonical c on c.code = m.canonical_code;

-- ── 4. Access: public read-only reference data ───────────────────────
alter table public.indicator_canonical enable row level security;
alter table public.indicator_code_map  enable row level security;
drop policy if exists "public read" on public.indicator_canonical;
drop policy if exists "public read" on public.indicator_code_map;
create policy "public read" on public.indicator_canonical for select to anon, authenticated using (true);
create policy "public read" on public.indicator_code_map  for select to anon, authenticated using (true);
grant select on public.indicator_canonical, public.indicator_code_map, public.impact_canonical to anon, authenticated;

commit;

-- ════════════════════════════════════════════════════════════════════
-- CHECK after running (expect 46 rows, 0 unmapped):
--   select count(*) from indicator_code_map;
--   select distinct indicator_code from impact
--   where indicator_code not in (select source_code from indicator_code_map);
-- ════════════════════════════════════════════════════════════════════
