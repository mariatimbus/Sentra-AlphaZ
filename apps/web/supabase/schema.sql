-- SENTRA · login with email + NFC wristband.
-- Run once in Supabase → SQL Editor. Safe to read top to bottom: every table has RLS on.
--
-- How it works
--   * A wristband holds a random 192-bit token (NDEF text record "sentra:wb:<token>").
--     The database keeps only its SHA-256 hash, so a leaked table cannot be written back onto tags.
--   * Logging in needs both: the email account (Supabase Auth) and the wristband issued to that account.
--     A tag alone is not a login, and the tag's chip UID is never used (it is readable and clonable).
--   * Only admins issue or revoke wristbands. Issuing a new one revokes the previous one.
--   * Roles live in public.profiles and can only be changed by an admin.

create extension if not exists pgcrypto with schema extensions;

do $$ begin
  create type public.app_role as enum ('admin', 'volunteer');
exception when duplicate_object then null; end $$;

create table if not exists public.profiles (
  id uuid primary key references auth.users (id) on delete cascade,
  email text not null,
  display_name text not null,
  role public.app_role not null default 'volunteer',
  created_at timestamptz not null default now()
);

create table if not exists public.wristbands (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references public.profiles (id) on delete cascade,
  token_hash text not null unique,
  issued_by uuid references public.profiles (id),
  issued_at timestamptz not null default now(),
  revoked_at timestamptz
);
create unique index if not exists wristbands_one_active on public.wristbands (user_id) where revoked_at is null;

create table if not exists public.wristband_checks (
  id bigint generated always as identity primary key,
  user_id uuid not null references public.profiles (id) on delete cascade,
  checked_at timestamptz not null default now()
);
create index if not exists wristband_checks_recent on public.wristband_checks (user_id, checked_at desc);

-- every new auth user gets a volunteer profile
create or replace function public.handle_new_user() returns trigger
language plpgsql security definer set search_path = public as $$
begin
  insert into public.profiles (id, email, display_name)
  values (new.id, new.email, coalesce(new.raw_user_meta_data ->> 'name', split_part(new.email, '@', 1)));
  return new;
end $$;
-- only the auth.users trigger runs it; never callable through /rest/v1/rpc
revoke execute on function public.handle_new_user() from public, anon, authenticated;
drop trigger if exists on_auth_user_created on auth.users;
create trigger on_auth_user_created after insert on auth.users for each row execute function public.handle_new_user();

create or replace function public.is_admin() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.profiles where id = auth.uid() and role = 'admin')
$$;

alter table public.profiles enable row level security;
alter table public.wristbands enable row level security;
alter table public.wristband_checks enable row level security;

drop policy if exists "profiles: own or admin" on public.profiles;
create policy "profiles: own or admin" on public.profiles for select to authenticated using (id = (select auth.uid()) or (select public.is_admin()));
drop policy if exists "profiles: admin edits" on public.profiles;
create policy "profiles: admin edits" on public.profiles for update to authenticated using ((select public.is_admin())) with check ((select public.is_admin()));
drop policy if exists "wristbands: admin reads" on public.wristbands;
create policy "wristbands: admin reads" on public.wristbands for select to authenticated using ((select public.is_admin()));
drop policy if exists "checks: own" on public.wristband_checks;
create policy "checks: own" on public.wristband_checks for select to authenticated using (user_id = (select auth.uid()));
-- no insert/update/delete policies: wristbands and checks change only through the functions below

create or replace function public.hash_token(token text) returns text
language sql immutable set search_path = public, extensions as $$
  select encode(extensions.digest(token, 'sha256'), 'hex')
$$;

-- admin: issue a wristband for a user; returns the token ONCE so the phone can write it to the tag
create or replace function public.issue_wristband(target uuid) returns text
language plpgsql security definer set search_path = public, extensions as $$
declare t text;
begin
  if not public.is_admin() then raise exception 'Only admins can issue wristbands' using errcode = '42501'; end if;
  if not exists (select 1 from public.profiles where id = target) then raise exception 'Unknown user'; end if;
  t := translate(encode(extensions.gen_random_bytes(24), 'base64'), '+/=', '-_');
  update public.wristbands set revoked_at = now() where user_id = target and revoked_at is null;
  insert into public.wristbands (user_id, token_hash, issued_by) values (target, public.hash_token(t), auth.uid());
  return t;
end $$;

create or replace function public.revoke_wristband(target uuid) returns void
language plpgsql security definer set search_path = public as $$
begin
  if not public.is_admin() then raise exception 'Only admins can revoke wristbands' using errcode = '42501'; end if;
  update public.wristbands set revoked_at = now() where user_id = target and revoked_at is null;
end $$;

-- login step 2: is this the signed-in user's active wristband?
create or replace function public.verify_wristband(token text) returns boolean
language plpgsql security definer set search_path = public as $$
declare ok boolean;
begin
  if auth.uid() is null then return false; end if;
  select exists (select 1 from public.wristbands where user_id = auth.uid() and revoked_at is null and token_hash = public.hash_token(token)) into ok;
  if ok then insert into public.wristband_checks (user_id) values (auth.uid()); end if;
  return ok;
end $$;

-- any signed-in staff member: whose wristband is this? (name, role, still valid)
create or replace function public.lookup_wristband(token text)
returns table (display_name text, role public.app_role, active boolean, issued_at timestamptz)
language sql stable security definer set search_path = public as $$
  select p.display_name, p.role, w.revoked_at is null, w.issued_at
  from public.wristbands w join public.profiles p on p.id = w.user_id
  where auth.uid() is not null and w.token_hash = public.hash_token(token)
$$;

-- for future tables: `using (public.has_recent_wristband())` keeps data behind the wristband step server-side too
create or replace function public.has_recent_wristband() returns boolean
language sql stable security definer set search_path = public as $$
  select exists (select 1 from public.wristband_checks where user_id = auth.uid() and checked_at > now() - interval '12 hours')
$$;

revoke execute on function public.issue_wristband(uuid), public.revoke_wristband(uuid), public.verify_wristband(text),
  public.lookup_wristband(text), public.has_recent_wristband(), public.is_admin(), public.hash_token(text) from public, anon;
grant execute on function public.issue_wristband(uuid), public.revoke_wristband(uuid), public.verify_wristband(text),
  public.lookup_wristband(text), public.has_recent_wristband(), public.is_admin() to authenticated;

-- Role in the access token, so the offline hub (backend/) knows it without asking the database:
-- Supabase → Authentication → Hooks → Custom Access Token → public.custom_access_token_hook.
-- A role change reaches the token at its next refresh (at most 1 h).
create or replace function public.custom_access_token_hook(event jsonb) returns jsonb
language plpgsql stable set search_path = '' as $$
declare r public.app_role;
begin
  select role into r from public.profiles where id = (event ->> 'user_id')::uuid;
  return jsonb_set(event, '{claims,app_role}', to_jsonb(coalesce(r::text, 'volunteer')));
end $$;
grant usage on schema public to supabase_auth_admin;
grant execute on function public.custom_access_token_hook(jsonb) to supabase_auth_admin;
revoke execute on function public.custom_access_token_hook(jsonb) from authenticated, anon, public;
grant select on table public.profiles to supabase_auth_admin;
drop policy if exists "profiles: auth hook reads roles" on public.profiles;
create policy "profiles: auth hook reads roles" on public.profiles for select to supabase_auth_admin using (true);

-- First admin (run after that person has signed up once):
-- update public.profiles set role = 'admin' where email = 'your@email';
