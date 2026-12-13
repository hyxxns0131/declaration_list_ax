-- 화주 가명 2글자 확장 (HS 결정 12/12)
-- 한 글자 가명(A~Z)이 모두 쓰이면 두 글자(AA, AB … ZZ)를 이어서 준다.
-- 지운 화주의 가명은 계속 다시 쓰지 않는다(규칙 버전 기록이 가명으로 남기 때문, 12/10 설계 그대로).
-- shippers.alias(^[A-Z]{1,3}$)·rule_versions.shipper(^[A-Z]{1,3}사$) 검사는 이미 2글자를 허용하므로 표는 바꾸지 않는다.
create or replace function public.create_shipper(p_code_hmac text, p_shipper_name text, p_created_by text, p_unset jsonb)
 returns table(shipper_id text, alias text, existing boolean)
 language plpgsql
 security definer
 set search_path to 'public'
as $function$
#variable_conflict use_column
declare v_id text; v_alias text; n int;
begin
  perform pg_advisory_xact_lock(hashtext('create_shipper'));
  select s.shipper_id, s.alias into v_id, v_alias from shippers s where s.code_hmac = p_code_hmac;
  if found then return query select v_id, v_alias, true; return; end if;
  select coalesce(max(substring(s.shipper_id from 2)::int), 2) + 1 into n from shippers s where s.shipper_id like 'S%';
  v_id := 'S' || lpad(n::text, 4, '0');
  select a into v_alias from (
    select chr(c) as a, 1 as len from generate_series(ascii('A'), ascii('Z')) c
    union all
    select chr(c1) || chr(c2), 2 from generate_series(ascii('A'), ascii('Z')) c1, generate_series(ascii('A'), ascii('Z')) c2
  ) x where a not in (select s.alias from shippers s) order by len, a limit 1;
  if v_alias is null then raise exception 'alias_exhausted'; end if;
  insert into shippers(shipper_id, alias, code_hmac, shipper_name, created_by) values (v_id, v_alias, p_code_hmac, p_shipper_name, p_created_by);
  insert into shipper_settings(shipper_id, unset, updated_by) values (v_id, coalesce(p_unset, '[]'::jsonb), p_created_by);
  return query select v_id, v_alias, false;
end $function$;
