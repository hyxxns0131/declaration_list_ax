-- declaration_list · 화주 삭제를 공유 표에 반영 (2026-12-11, PM 요청 · LSY 작성, PM 적용 필요)
-- 문제: 한 PC에서 화주를 지우면 그 PC 사본에만 삭제 표시가 남고 공유 표(shippers)는 active로 남아 다른 PC에는 계속 보였다.
-- 해결: 프로그램 계정이 부를 수 있는 함수 ③ delete_shipper. 행을 지우지 않고 status만 'deleted'로 바꾼다(되살릴 수 있게).
--       다른 PC는 [새로고침]·화면 열기 때 shared.pull이 deleted를 받아 사본에도 삭제 표시한다(기존 동작).
-- 기본 화주 A·B는 지울 수 없다.
create or replace function public.delete_shipper(p_shipper_id text, p_deleted_by text)
returns table (shipper_id text, status text)
language plpgsql security definer set search_path = public as $$
#variable_conflict use_column
begin
  if p_shipper_id in ('A', 'B') then raise exception 'default_shipper'; end if;
  update shippers set status = 'deleted' where shippers.shipper_id = p_shipper_id;
  if not found then raise exception 'not_found'; end if;
  update shipper_settings set updated_by = p_deleted_by, updated_at = now()
   where shipper_settings.shipper_id = p_shipper_id;
  return query select p_shipper_id, 'deleted'::text;
end $$;

revoke all on function public.delete_shipper(text, text) from public, anon;
grant execute on function public.delete_shipper(text, text) to authenticated;
