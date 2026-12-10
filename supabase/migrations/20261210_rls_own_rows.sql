-- ════════════════════════════════════════════════════════════════════
-- LCA Lab: Row Level Security, sharing model A
-- Each signed-in user can only see and change their own projects and
-- custom products (and everything inside their projects).
-- The anon (not signed in) role loses all access to these tables.
--
-- Run in the Supabase SQL editor. It runs in one transaction: if any
-- statement fails, nothing is changed.
--
-- Tables covered:
--   custom_product, project                     (get a user_id owner column)
--   project_assembly -> project                 (via project_id)
--   assembly_item    -> project_assembly        (via assembly_id)
--   lifecycle_stage  -> project                 (via project_id)
--   stage_item       -> lifecycle_stage         (via stage_id)
--   a3_waste         -> lifecycle_stage         (via stage_id)
-- Child tables that don't exist in this database are skipped.
--
-- Public EPD data (process, impact, contact, ...) is NOT changed here.
-- ════════════════════════════════════════════════════════════════════

begin;

-- ── 1. Owner columns ─────────────────────────────────────────────────
-- New rows get the signed-in user's id automatically (default auth.uid()),
-- so the frontend doesn't need to send user_id.
alter table public.custom_product
  add column if not exists user_id uuid default auth.uid()
  references auth.users(id) on delete set null;

alter table public.project
  add column if not exists user_id uuid default auth.uid()
  references auth.users(id) on delete set null;

create index if not exists custom_product_user_id_idx on public.custom_product(user_id);
create index if not exists project_user_id_idx        on public.project(user_id);

-- ── 2. Enable RLS, remove old policies, lock out anon ─────────────────
do $$
declare
  t   text;
  pol text;
begin
  foreach t in array array['custom_product','project','project_assembly',
                           'assembly_item','lifecycle_stage','stage_item','a3_waste']
  loop
    if to_regclass('public.' || t) is not null then
      execute format('alter table public.%I enable row level security', t);

      -- Drop every existing policy on the table (e.g. "allow all for anon"),
      -- so only the policies below apply.
      for pol in
        select policyname from pg_policies where schemaname = 'public' and tablename = t
      loop
        execute format('drop policy %I on public.%I', pol, t);
      end loop;

      execute format('revoke all on public.%I from anon', t);
      execute format('grant select, insert, update, delete on public.%I to authenticated', t);
    end if;
  end loop;
end $$;

-- ── 3. Policies: tables with an owner column ──────────────────────────
create policy "own rows" on public.custom_product
  for all to authenticated
  using      (user_id = auth.uid())
  with check (user_id = auth.uid());

create policy "own rows" on public.project
  for all to authenticated
  using      (user_id = auth.uid())
  with check (user_id = auth.uid());

-- ── 4. Policies: child tables, owned through their parent project ─────
do $$
begin
  if to_regclass('public.project_assembly') is not null then
    execute $p$
      create policy "via own project" on public.project_assembly
        for all to authenticated
        using      (exists (select 1 from public.project p
                            where p.id = project_assembly.project_id and p.user_id = auth.uid()))
        with check (exists (select 1 from public.project p
                            where p.id = project_assembly.project_id and p.user_id = auth.uid()))
    $p$;
  end if;

  if to_regclass('public.assembly_item') is not null then
    execute $p$
      create policy "via own project" on public.assembly_item
        for all to authenticated
        using      (exists (select 1 from public.project_assembly a
                            join public.project p on p.id = a.project_id
                            where a.id = assembly_item.assembly_id and p.user_id = auth.uid()))
        with check (exists (select 1 from public.project_assembly a
                            join public.project p on p.id = a.project_id
                            where a.id = assembly_item.assembly_id and p.user_id = auth.uid()))
    $p$;
  end if;

  if to_regclass('public.lifecycle_stage') is not null then
    execute $p$
      create policy "via own project" on public.lifecycle_stage
        for all to authenticated
        using      (exists (select 1 from public.project p
                            where p.id = lifecycle_stage.project_id and p.user_id = auth.uid()))
        with check (exists (select 1 from public.project p
                            where p.id = lifecycle_stage.project_id and p.user_id = auth.uid()))
    $p$;
  end if;

  if to_regclass('public.stage_item') is not null then
    execute $p$
      create policy "via own project" on public.stage_item
        for all to authenticated
        using      (exists (select 1 from public.lifecycle_stage s
                            join public.project p on p.id = s.project_id
                            where s.id = stage_item.stage_id and p.user_id = auth.uid()))
        with check (exists (select 1 from public.lifecycle_stage s
                            join public.project p on p.id = s.project_id
                            where s.id = stage_item.stage_id and p.user_id = auth.uid()))
    $p$;
  end if;

  if to_regclass('public.a3_waste') is not null then
    execute $p$
      create policy "via own project" on public.a3_waste
        for all to authenticated
        using      (exists (select 1 from public.lifecycle_stage s
                            join public.project p on p.id = s.project_id
                            where s.id = a3_waste.stage_id and p.user_id = auth.uid()))
        with check (exists (select 1 from public.lifecycle_stage s
                            join public.project p on p.id = s.project_id
                            where s.id = a3_waste.stage_id and p.user_id = auth.uid()))
    $p$;
  end if;
end $$;

commit;

-- ════════════════════════════════════════════════════════════════════
-- AFTER RUNNING: give existing rows an owner
-- Rows created before this migration have user_id = NULL and are now
-- hidden from everyone. Once the account exists (sign up in the app, or
-- Supabase dashboard -> Authentication -> Add user), assign them:
--
--   update public.project        set user_id = (select id from auth.users where email = 'you@lindner-group.com') where user_id is null;
--   update public.custom_product set user_id = (select id from auth.users where email = 'you@lindner-group.com') where user_id is null;
--
-- CHECK: RLS is on and the policies exist
--
--   select relname, relrowsecurity from pg_class
--   where relname in ('custom_product','project','project_assembly','assembly_item','lifecycle_stage','stage_item','a3_waste');
--   select tablename, policyname, roles, cmd from pg_policies where schemaname = 'public' order by tablename;
-- ════════════════════════════════════════════════════════════════════
