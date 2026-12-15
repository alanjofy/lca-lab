-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: exclude three PregyMetal EPDs with swapped ADP indicators
--
-- In the source data ADPE and ADPF are swapped: ADP minerals & metals comes out
-- at about 25 kg Sb eq/kg, which is implausible. These EPDs are hidden from search
-- and the BOM EPD picker by default (see 20261214_process_exclusion.sql).
--
-- Already applied on the live database; this file is the record. Safe to run again.
-- ════════════════════════════════════════════════════════════════════

update public.process
set excluded = true,
    exclusion_reason = 'ADPE and ADPF swapped in the source data (ADP minerals & metals about 25 kg Sb eq/kg, implausible)'
where uuid::text in ('5d2ccac4-326e-4c68-b8c9-24a1998ae556',
                     '92a13cd4-9d7a-4a2f-9d42-01bef3d6ae14',
                     'ba8b9e96-e813-4e80-97d7-6a30496a4a47');

-- CHECK (optional): expect 3 rows
--   select uuid, name_en, exclusion_reason from public.process
--   where uuid::text in ('5d2ccac4-326e-4c68-b8c9-24a1998ae556',
--                        '92a13cd4-9d7a-4a2f-9d42-01bef3d6ae14',
--                        'ba8b9e96-e813-4e80-97d7-6a30496a4a47');
