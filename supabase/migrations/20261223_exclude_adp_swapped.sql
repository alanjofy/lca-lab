-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: exclude 34 EPDs with ADPE and ADPF swapped in the source data
--
-- Found by the Data quality page (rule "Likely swapped": ADPE > 0.01 kg Sb eq/kg and
-- ADPF < 0.1 MJ/kg). Verified on 15 Dec 2026 against the OEKOBAUDAT process XML in the
-- stored version: the value under the ADP minerals & metals method
-- (b2ad6494-c78d-11e6-9d9d-cec0c932ce01) is the fossil figure and vice versa
-- (b2ad6110-c78d-11e6-9d9d-cec0c932ce01); our stored values equal the XML (A1-A3, or
-- A1 + A2 + A3 for MAGNA3 and the AAC panel). Same method UUIDs as normal EPDs, so the
-- import mapping is correct and the error is in the source.
--
-- Explicit uuids, not the rule, so running it again gives the same result.
-- The three PregyMetal EPDs with the same error are in 20261222_exclude_pregymetal.sql.
-- Hidden from search and the BOM EPD picker by default (see 20261214_process_exclusion.sql).
--
-- Already applied on the live database; this file is the record. Safe to run again.
-- ════════════════════════════════════════════════════════════════════

update public.process
set excluded = true,
    exclusion_reason = 'ADPE and ADPF swapped in the source data (verified against the ÖKOBAUDAT XML, 15 Dec 2026)'
where uuid::text in (
  '68f6b7a6-7c5f-4cfd-9056-832e06e9bf10',  -- AF/ArmaFlex Class O insulation for industrial and building installation (00.01.000)
  '3106ccac-01cc-467f-8bff-8a515c575928',  -- AF/ArmaFlex Evo insulation for industrial and building installation (00.02.000)
  'ada6f16c-96d9-48a3-a5fd-80f03fb45025',  -- AF/ArmaFlex insulation for industrial and building installation (00.02.000)
  'b946d5e8-dd2f-42b2-a6cf-bbf4fd318c6d',  -- ArmaFlex Ultima insulation for industrial and building installation (00.01.000)
  'cf2e106f-ddf5-4265-ae3e-5df9b1297c48',  -- Autoclaved Aerated Concrete Reinforced Panel (00.02.000)
  'b6306a21-cb84-4992-bf23-8f4992ab132f',  -- ClayTec clay plaster Mineral 20, earth-moist (00.00.027)
  '0aea476b-e08d-4374-8a78-a6abe6bbd74f',  -- Viega - ManaBloc (PureFlow) (00.00.012)
  'a70d7d77-f721-4fe3-8baf-5636008163da',  -- Viega - Megapress (00.00.017)
  '21b8a44c-9142-451e-b55b-5242036c3fa0',  -- Viega - Pex pipe (PureFlow) (00.00.012)
  '19a7438f-8fc8-4fc9-a6b7-248968cb5eb0',  -- Viega - PureFlow Crimp (00.00.011)
  '689a375c-778e-40eb-bf9e-6448fefa6e94',  -- Cosmofin/Monarplan (00.02.000)
  '6d75893c-b5ff-4314-8470-2a8f584988a4',  -- Dry leveling fill - Dr. Carl Riffer Baustoffe GmbH & Co. KG - Rotocell (00.00.012)
  'd0c5f885-d25e-4838-a269-cc5b676b79eb',  -- Glass ceramic - MAGNA Glaskeramik GmbH - MAGNA glass ceramic (2022) (00.00.022)
  'e603a04e-3f1b-4441-97e4-1f47e02fb03b',  -- HT/ArmaFlex insulation for industrial and building installation (00.01.000)
  '08353314-1b41-4e88-a7cc-34ab0735151c',  -- Locks and hardware for windows, doors and gates - KFV Karl Fliether GmbH & Co. K (00.00.001)
  '7489c743-3b75-4f52-99a5-d7255382c981',  -- MAGNA3 50-40/60/80 (Cast Iron) (00.07.100)
  'a56fae8f-2c29-410f-95a9-a2793c369c0c',  -- NH/ArmaFlex insulation for industrial and building installation (00.02.000)
  '9568cebf-246d-4002-a94f-05e26517251d',  -- NH/ArmaFlex Smart insulation for industrial and building installation (00.03.000)
  'a3cbfec7-6e44-4b0a-b124-afca92a4d934',  -- RESITRIX® MB und CL (00.03.000)
  'bbfb702c-6a45-4503-8888-5aeadaed8e25',  -- RESITRIX® SK W Full Bond, RESITRIX® SW und RESITRIX® SK Partial Bond (00.02.000)
  '5b664dff-a349-4574-a766-ba6fc5db2db2',  -- SH/ArmaFlex insulation for industrial and building installation (00.01.000)
  'b5268215-2a5a-4516-a72f-3b53eda82ef1',  -- Sikaplan VGWT (00.01.000)
  '9d02c5e4-fe42-4ef5-98de-683ed334d4fd',  -- Viega - Fonterra accessories (00.00.012)
  'f6fbb446-db01-47e1-93f3-375d77f4cf37',  -- Viega - Fonterra control system (00.00.013)
  'f4d8991a-f641-4ffb-bdae-d42fc9bfd38c',  -- Viega - Fonterra panel (00.00.024)
  'adf8d30e-cd36-4080-8e7a-8a4930968286',  -- Viega - Fonterra pipe (00.00.012)
  '285de5b0-358c-48f6-adaa-c1b07b3fa1cb',  -- Tectofin RG (00.03.000)
  '85c11207-15b5-40b6-9c04-59ecea9eb339',  -- Tectofin RV plus, Tectofin SK (00.03.000)
  'a2b4475d-baec-4f99-a954-ea3f6c30f209',  -- Rodeca GmbH - Light building element 30mm (00.00.004)
  '5477ad1a-daf4-4c10-bdee-df1abe849386',  -- Rodeca GmbH - Light building element 40mm (00.00.003)
  '49c8eca3-48f1-4875-99bf-525eaf91ac26',  -- Rodeca GmbH - Light building element 50mm (00.00.003)
  '44843ed7-42ef-4ac9-8be1-12bfeeacfa52',  -- Rodeca GmbH - Light building element 60mm (00.00.003)
  'cc83a064-0e08-4822-a4c7-ec165e66ad45',  -- Wolfin GWSK (00.03.000)
  'ca16d946-d4a1-4c19-b623-540a562c7941'   -- Wolfin IB (00.04.000)
);

-- CHECK (optional): expect 34 rows, all excluded with the reason above
--   select count(*), bool_and(excluded), min(exclusion_reason) from public.process
--   where exclusion_reason = 'ADPE and ADPF swapped in the source data (verified against the ÖKOBAUDAT XML, 15 Dec 2026)';
