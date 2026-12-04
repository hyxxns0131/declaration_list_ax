-- declaration_list · 규칙 버전 기록 보강 (2026-12-04, JUJ 요청 ④ — docs/notes/JUJ/rule-versions-pm-questions.md 5장)
-- 여러 번 실행해도 같은 결과가 나오게 썼다.
--
-- A. 시작 시각: started_at(timestamptz)에 날짜·시·분·초·시간대를 그대로 둔다. valid_from(날짜)은 목록·검색용으로 남긴다.
-- B. 시작일 미상: 버전 기록 전부터 쓰던 규칙 → started_at·valid_from 둘 다 비우고 start_unknown = true.
--    임의 날짜를 넣지 않는다. 시작일이 있으면 start_unknown = false (둘이 어긋나면 check로 막는다).
-- C. 새 화주: 가명 형식을 '약칭 1~3자 + 사'(C사, AB사 …)로 넓힌다(화주 등록 약칭 ^[A-Z]{1,3}$와 같음).
--    내부 화주 id(S0003 등)·실명·통관고유부호는 표에 넣지 않는다.
-- 권한은 그대로: authenticated는 읽기·추가만, 고치기·지우기 없음.

alter table public.rule_versions add column if not exists started_at timestamptz;
alter table public.rule_versions add column if not exists start_unknown boolean not null default false;
alter table public.rule_versions alter column valid_from drop not null;

alter table public.rule_versions drop constraint if exists rule_versions_shipper_check;
alter table public.rule_versions add constraint rule_versions_shipper_check
  check (shipper ~ '^[A-Z]{1,3}사$');

alter table public.rule_versions drop constraint if exists rule_versions_start_check;
alter table public.rule_versions add constraint rule_versions_start_check
  check (
    (start_unknown and valid_from is null and started_at is null)
    or (not start_unknown and valid_from is not null)
  );

alter table public.rule_versions drop constraint if exists rule_versions_started_day_check;
alter table public.rule_versions add constraint rule_versions_started_day_check
  check (started_at is null or valid_from is not null);

-- 칸이 늘어도 권한은 표 단위라 그대로다. 혹시 몰라 한 번 더 거둔다.
revoke update, delete, truncate on public.rule_versions from anon, authenticated;
revoke all on public.rule_versions from anon;
grant select, insert on public.rule_versions to authenticated;
