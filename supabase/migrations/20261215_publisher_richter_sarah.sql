-- LCA Lab: 27 process rows have the Bau EPD contact person "Richter Sarah" as publisher.
-- Same rule as normalise_publisher() in scripts/reimport_oekobaudat.py ('Bau EPD' <- bau\s*epd | richter\s+sarah).
-- Safe to run more than once. CHECK afterwards: select count(*) from public.process where publisher ~* 'richter\s+sarah';  -- expect 0
update public.process set publisher = 'Bau EPD' where publisher ~* 'richter\s+sarah';
