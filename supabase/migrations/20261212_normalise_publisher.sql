-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: one spelling per EPD program operator in process.publisher
-- Same rules as normalise_publisher() in scripts/reimport_oekobaudat.py,
-- which applies them to everything it writes from now on.
-- Other publishers (e.g. 'Dachverband Lehm e.V.') are only trimmed.
-- Safe to run any time and re-runnable. Runs in one transaction.
-- ════════════════════════════════════════════════════════════════════

begin;

update public.process
set publisher = case
    when publisher ~* 'institut\s+bauen\s+und\s+umwelt|\mIBU\M|ibu-epd'                                     then 'IBU'
    when publisher ~* 'kiwa|ecobility'                                                                        then 'Kiwa-Ecobility Experts'
    when publisher ~* '\mift\M|rosenheim'                                                                     then 'ift Rosenheim'
    when publisher ~* 'bau\s*epd'                                                                             then 'Bau EPD'
    when publisher ~* '\mBBSR\M|bundesinstitut\s+f.r\s+bau|federal\s+institute\s+for\s+research\s+on\s+building' then 'BBSR'
    else btrim(publisher)
  end
where publisher is not null
  and publisher is distinct from (case
    when publisher ~* 'institut\s+bauen\s+und\s+umwelt|\mIBU\M|ibu-epd'                                     then 'IBU'
    when publisher ~* 'kiwa|ecobility'                                                                        then 'Kiwa-Ecobility Experts'
    when publisher ~* '\mift\M|rosenheim'                                                                     then 'ift Rosenheim'
    when publisher ~* 'bau\s*epd'                                                                             then 'Bau EPD'
    when publisher ~* '\mBBSR\M|bundesinstitut\s+f.r\s+bau|federal\s+institute\s+for\s+research\s+on\s+building' then 'BBSR'
    else btrim(publisher)
  end);

create index if not exists process_publisher_idx   on public.process(publisher);
create index if not exists process_valid_until_idx on public.process(valid_until);

commit;

-- CHECK (expect IBU 1681, BBSR 670, Kiwa-Ecobility Experts 346, ift Rosenheim 271, Bau EPD 32, plus the small ones):
--   select publisher, count(*) from process group by 1 order by 2 desc;
