-- declaration_list · 규칙 버전 '마지막 날 수정' 줄 (2026-12-04, HS 결정)
-- 마지막 날(valid_to)은 저장 때 담당자가 반드시 적는다. 나중에 고치고 싶으면 원래 줄을 고치거나 지우지 않고
-- 아래에 '마지막 날 수정' 한 줄을 추가한다(kind = 'end_fix', corrects = 고칠 버전 id). 보기 화면은 가장 최근 수정 값과
-- 수정 이력을 함께 보인다(core/storage/rule_versions.py with_fixes).
-- 여러 번 실행해도 같은 결과가 나오게 썼다. 권한은 그대로: authenticated는 읽기·추가만, 고치기·지우기 없음.

alter table public.rule_versions add column if not exists kind text not null default 'version';
alter table public.rule_versions add column if not exists corrects bigint
  references public.rule_versions (id);

alter table public.rule_versions drop constraint if exists rule_versions_kind_check;
alter table public.rule_versions add constraint rule_versions_kind_check
  check (kind in ('version', 'end_fix'));

-- 수정 줄은 번호가 없다(버전 번호는 규칙 기간 줄만 1, 2, 3 …). unique (shipper, version_no)는 null을 겹침으로 보지 않는다.
alter table public.rule_versions alter column version_no drop not null;

alter table public.rule_versions drop constraint if exists rule_versions_fix_shape_check;
alter table public.rule_versions add constraint rule_versions_fix_shape_check
  check (
    (kind = 'version' and corrects is null and version_no is not null)
    or (kind = 'end_fix' and corrects is not null and version_no is null and valid_to is not null)
  );

-- 수정 줄은 같은 화주의 '규칙 기간' 줄만 고칠 수 있다(다른 화주·수정 줄을 가리키면 거절).
create or replace function public.rule_versions_check_fix()
returns trigger
language plpgsql
set search_path = public
as $$
declare
  target record;
begin
  if new.kind <> 'end_fix' then
    return new;
  end if;
  select shipper, kind into target from public.rule_versions where id = new.corrects;
  if target is null or target.kind <> 'version' or target.shipper <> new.shipper then
    raise exception 'end_fix must correct a version row of the same shipper';
  end if;
  return new;
end;
$$;

drop trigger if exists rule_versions_check_fix on public.rule_versions;
create trigger rule_versions_check_fix
  before insert on public.rule_versions
  for each row execute function public.rule_versions_check_fix();

create index if not exists rule_versions_corrects_idx on public.rule_versions (corrects);

revoke update, delete, truncate on public.rule_versions from anon, authenticated;
revoke all on public.rule_versions from anon;
grant select, insert on public.rule_versions to authenticated;
