-- declaration_list · 기업 설정(화주 규칙) 버전 기록 (2026-12-03, PM 결정 A안)
-- 기업 설정을 저장할 때 '그 규칙 기간'의 규칙과 결과물(검역이력·품목사항)을 한 줄씩 쌓는다.
-- 여러 번 실행해도 같은 결과가 나오게 썼다(if not exists, drop policy if exists).
--
-- 원칙
-- - 결과물만 둔다(선적서류 원본·추출 글자는 넣지 않는다). 화주는 가명(A사·B사)만. 드라이브·시트 ID 없음.
-- - 이 표만 예외로 로그인한 프로그램 계정(authenticated)이 '추가(insert)'만 할 수 있다.
--   고치기(update)·지우기(delete)는 정책이 없어 막힌다 → 이미 쌓인 버전은 그대로 남는다.
-- - 잘못 쌓인 기록 정리, 표·정책 변경은 PM만(service_role = secret 키, PM만 보관).
-- - 다른 표(공개 정보, samc_*)는 지금처럼 읽기만.

create table if not exists public.rule_versions (
  id          bigint generated always as identity primary key,
  shipper     text not null check (shipper ~ '^[A-Z]사$'),   -- 가명만(A사·B사)
  version_no  integer not null check (version_no > 0),        -- 화주별 1, 2, 3 …
  name        text not null check (char_length(name) between 1 and 200),  -- 버전 이름(이름 규칙은 기업 설정 화면이 정함)
  valid_from  date not null,                                  -- 적용 시작일(자동: 그 규칙을 저장한 날)
  valid_to    date,                                           -- 적용 마지막 날(담당자가 적음, 비우면 미정)
  changed     jsonb not null default '[]'::jsonb,             -- 바뀐 설정 [{key, before, after}]
  rules       jsonb not null,                                 -- 그 기간의 규칙 전체
  snapshot    jsonb not null,                                 -- 그 시점 결과물(검역이력·품목사항, 가명)
  created_at  timestamptz not null default now(),
  unique (shipper, version_no),
  check (valid_to is null or valid_to >= valid_from)
);

create index if not exists rule_versions_shipper_idx on public.rule_versions (shipper, version_no desc);

alter table public.rule_versions enable row level security;

drop policy if exists "read rule_versions"   on public.rule_versions;
drop policy if exists "insert rule_versions" on public.rule_versions;
create policy "read rule_versions"   on public.rule_versions for select to authenticated using (true);
create policy "insert rule_versions" on public.rule_versions for insert to authenticated with check (true);

-- 정책이 없어도 막히지만, 권한 자체도 거둔다(실수로 정책을 더해도 고치기·지우기 불가).
revoke update, delete, truncate on public.rule_versions from anon, authenticated;
revoke all on public.rule_versions from anon;
grant select, insert on public.rule_versions to authenticated;
