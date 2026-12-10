-- (2026-12-10 Supabase 적용, HS 요청) · declaration_list · 화주 목록·화주 설정 공유 (2026-12-10, HS 요청)
-- 목적: 화주 추가·화주 설정을 PC마다 따로 두지 않고 Supabase 한 곳에 둔다. [새로고침] 때 받아 온다.
-- 원칙
-- - 화면 표시용 화주명(화주 추가 때 적은 이름)은 넣는다(HS 결정 12/10, 로그인 계정만 읽기). 회사 동의는 열린 질문.
--   통관고유부호 원문·드라이브/시트 ID는 넣지 않는다. 규칙 버전·드라이브 폴더 이름·파일명은 지금처럼 가명만.
-- - 통관고유부호는 HMAC 값만(키는 .env SHIPPER_CODE_PEPPER, 팀 공유·저장소 제외) → 같은 회사 중복 등록만 막는다.
-- - 프로그램 계정(authenticated)은 표에 직접 쓰지 못하고, 아래 함수 2개로만 쓴다(security definer).
--   함수 안에서 가명·id 배정, 중복 검사, 설정 충돌 검사를 한 번에(트랜잭션) 한다.
-- - 지우기는 하지 않는다(상태만 deleted). 표·함수 변경은 PM만(service_role).

create table if not exists public.shippers (
  shipper_id   text primary key check (shipper_id ~ '^(S[0-9]{4}|A|B)$'),  -- 내부 id S0003 …(기본 화주는 A·B)
  alias        text not null unique check (alias ~ '^[A-Z]{1,3}$'),   -- 가명 C, D … (전 팀 공통, 겹치지 않음)
  code_hmac    text not null unique,                                  -- 통관고유부호 HMAC(원문 아님)
  shipper_name text not null check (char_length(shipper_name) between 1 and 100), -- 화면 표시용 화주명(화주 추가 때 입력)
  status       text not null default 'active' check (status in ('active','deleted')),
  created_by   text not null default '',                              -- 만든 PC 표시(이니셜 등, 실명 아님)
  created_at   timestamptz not null default now()
);

create table if not exists public.shipper_settings (
  shipper_id   text primary key references public.shippers(shipper_id),
  revision     integer not null default 1 check (revision > 0),       -- 저장할 때마다 +1 (충돌 검사)
  "values"     jsonb not null default '{}'::jsonb,                    -- 기본값과 다른 규칙만(지금 shipper_settings.json의 values)
  unset        jsonb not null default '[]'::jsonb,                    -- 미설정 규칙 키 목록
  exceptions   jsonb not null default '[]'::jsonb,                    -- 예외 스위치 이유·근거(RULES 11-12)
  updated_by   text not null default '',
  updated_at   timestamptz not null default now()
);

alter table public.shippers enable row level security;
alter table public.shipper_settings enable row level security;
drop policy if exists "read shippers" on public.shippers;
drop policy if exists "read shipper_settings" on public.shipper_settings;
create policy "read shippers"         on public.shippers         for select to authenticated using (true);
create policy "read shipper_settings" on public.shipper_settings for select to authenticated using (true);
revoke all on public.shippers, public.shipper_settings from anon;
revoke insert, update, delete, truncate on public.shippers, public.shipper_settings from authenticated;
grant select on public.shippers, public.shipper_settings to authenticated;

-- ① 화주 추가: 가명·id를 여기서 정한다. 같은 부호가 이미 있으면 새로 만들지 않고 그 화주를 돌려준다(existing=true).
create or replace function public.create_shipper(p_code_hmac text, p_shipper_name text, p_created_by text, p_unset jsonb)
returns table (shipper_id text, alias text, existing boolean)
language plpgsql security definer set search_path = public as $$
#variable_conflict use_column
declare v_id text; v_alias text; n int;
begin
  perform pg_advisory_xact_lock(hashtext('create_shipper'));          -- 동시에 만들어도 한 명씩
  select s.shipper_id, s.alias into v_id, v_alias from shippers s where s.code_hmac = p_code_hmac;
  if found then return query select v_id, v_alias, true; return; end if;
  select coalesce(max(substring(s.shipper_id from 2)::int), 2) + 1 into n from shippers s where s.shipper_id like 'S%';
  v_id := 'S' || lpad(n::text, 4, '0');
  -- 가명: 쓰지 않은 첫 글자(C, D …, 지운 화주 가명도 다시 안 씀). A·B는 기본 화주용으로 미리 넣어 둔다
  select a into v_alias from (
    select chr(c) as a from generate_series(ascii('A'), ascii('Z')) c
  ) x where a not in (select s.alias from shippers s) order by a limit 1;
  if v_alias is null then raise exception 'alias_exhausted'; end if;   -- 2·3글자 가명은 필요할 때 확장
  insert into shippers(shipper_id, alias, code_hmac, shipper_name, created_by) values (v_id, v_alias, p_code_hmac, p_shipper_name, p_created_by);
  insert into shipper_settings(shipper_id, unset, updated_by) values (v_id, coalesce(p_unset, '[]'::jsonb), p_created_by);
  return query select v_id, v_alias, false;
end $$;

-- ② 화주 설정 저장: 내가 불러온 revision과 지금 revision이 다르면 저장하지 않고 conflict(다른 사람이 먼저 바꿈).
create or replace function public.save_shipper_settings(
  p_shipper_id text, p_expected_revision int, p_values jsonb, p_unset jsonb, p_exceptions jsonb, p_updated_by text)
returns table (revision int, conflict boolean)
language plpgsql security definer set search_path = public as $$
#variable_conflict use_column
declare cur int;
begin
  select ss.revision into cur from shipper_settings ss where ss.shipper_id = p_shipper_id for update;
  if not found then raise exception 'not_found'; end if;
  if cur <> p_expected_revision then return query select cur, true; return; end if;
  update shipper_settings set revision = cur + 1, "values" = p_values, unset = p_unset,
         exceptions = p_exceptions, updated_by = p_updated_by, updated_at = now()
   where shipper_id = p_shipper_id;
  return query select cur + 1, false;
end $$;

revoke all on function public.create_shipper(text, text, text, jsonb) from public, anon;
revoke all on function public.save_shipper_settings(text, int, jsonb, jsonb, jsonb, text) from public, anon;
grant execute on function public.create_shipper(text, text, text, jsonb) to authenticated;
grant execute on function public.save_shipper_settings(text, int, jsonb, jsonb, jsonb, text) to authenticated;

-- 기본 화주 A·B(가명 예약). 부호 HMAC 자리는 고정 표시값(실제 부호 아님)
insert into public.shippers(shipper_id, alias, code_hmac, shipper_name, created_by)
values ('A','A','base:A','A사(가전)','PM'), ('B','B','base:B','B사(주방용품)','PM')
on conflict do nothing;
insert into public.shipper_settings(shipper_id, updated_by)
values ('A','PM'), ('B','PM')
on conflict do nothing;
