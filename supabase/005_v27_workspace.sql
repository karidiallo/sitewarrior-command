-- ADDITIVE migration for SiteWarrior Command Center V2.7.
-- Run only on the EXISTING project with public.members and sw_records.
-- Does not alter or delete legacy records or initialize with demo data.
begin;
-- Legacy files define this inline CHECK; PostgreSQL names it members_display_name_check.
alter table public.members drop constraint if exists members_display_name_check;
alter table public.members add constraint members_display_name_check
  check (display_name in ('Kari','Adi','Martyna'));

create table if not exists public.sw_v27_workspace (
  id smallint primary key check (id=1),
  payload jsonb not null check (jsonb_typeof(payload)='object'),
  revision bigint not null check (revision>0),
  updated_at timestamptz not null default now(),
  updated_by uuid references auth.users(id) on delete set null
);
alter table public.sw_v27_workspace enable row level security;
revoke all on public.sw_v27_workspace from public,anon,authenticated;
grant select on public.sw_v27_workspace to authenticated;
drop policy if exists "V27 members may read" on public.sw_v27_workspace;
create policy "V27 members may read" on public.sw_v27_workspace for select to authenticated
  using (exists (select 1 from public.members m where m.user_id=(select auth.uid())));

-- Atomic compare-and-swap. No direct client writes, no overwrite on stale revisions.
create or replace function public.sw_v27_save(p_expected_revision bigint,p_payload jsonb)
returns bigint language plpgsql security definer set search_path='' as $$
declare next_revision bigint;
begin
  if (select auth.uid()) is null or not exists (
    select 1 from public.members m where m.user_id=(select auth.uid())
  ) then raise exception 'SiteWarrior membership required' using errcode='42501'; end if;
  if p_expected_revision is null or p_expected_revision<0 or p_payload is null
    or jsonb_typeof(p_payload) is distinct from 'object'
    or octet_length(p_payload::text)>4194304
    or (p_payload->>'version') is distinct from '1'
    or jsonb_typeof(p_payload->'tasks') is distinct from 'array'
    or jsonb_typeof(p_payload->'deals') is distinct from 'array'
    or jsonb_typeof(p_payload->'messages') is distinct from 'array'
    or jsonb_typeof(p_payload->'mindmap') is distinct from 'object'
  then raise exception 'Invalid V2.7 snapshot (max 4 MiB)' using errcode='22023'; end if;
  if p_expected_revision=0 then
    insert into public.sw_v27_workspace(id,payload,revision,updated_by)
    values(1,p_payload,1,(select auth.uid())) on conflict (id) do nothing
    returning revision into next_revision;
  else
    update public.sw_v27_workspace set payload=p_payload,revision=revision+1,
      updated_at=now(),updated_by=(select auth.uid())
    where id=1 and revision=p_expected_revision returning revision into next_revision;
  end if;
  if next_revision is null then raise exception 'Workspace revision conflict' using errcode='40001'; end if;
  return next_revision;
end; $$;
revoke all on function public.sw_v27_save(bigint,jsonb) from public,anon,authenticated;
grant execute on function public.sw_v27_save(bigint,jsonb) to authenticated;
commit;

-- Martyna: first create/confirm her account in Authentication > Users.
-- Copy her actual User UID and execute the following separately after replacing the placeholder.
-- insert into public.members(user_id,display_name) values ('MARTYNA_AUTH_USER_UUID'::uuid,'Martyna');
-- Verify memberships:
-- select user_id,display_name from public.members order by display_name;
