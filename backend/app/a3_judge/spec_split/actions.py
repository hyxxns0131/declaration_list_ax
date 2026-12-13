"""세트 나눔 행의 X(지우기) 팝업 선택(12/09 LSY): ① 하나로 합치기 ② 세트 전체 지우기. 담당: LSY
행 지우기·다시 판단은 기능 1 공개 함수(a1_history.rows.service)만 부른다."""

from app.a3_judge.spec_split import store
from app.core.errors import AppError
from app.core.storage import work_db


def _set(row_id: str) -> tuple[str, str, list[str]]:
    """(화주, 원래 행 id, 짝 행 id들)."""
    row = work_db.get_row(row_id)
    if not row:
        raise AppError("not_found", "행이 없습니다.", 404)
    parent = row.parent_row_id or row.row_id
    kids = [r.row_id for r in work_db.list_rows(row.shipper_id) if r.parent_row_id == parent]
    return row.shipper_id, parent, kids


def merge(row_id: str) -> dict:
    """짝 행을 지우고 원래 행 하나로(다시 판단해도 다시 나누지 않음). 승인된 짝 행이 있으면 거부."""
    from app.a1_history.rows import service as rows

    shipper_id, parent, kids = _set(row_id)
    store.set_off(shipper_id, parent)
    for k in kids:
        rows.delete_row(k)
    rows.rejudge(shipper_id, [parent])  # 원래 행의 재질 구분·영문명을 세트 하나로 되돌림
    return {"row_id": parent, "removed": len(kids)}


def delete_set(row_id: str) -> dict:
    """원래 행과 짝 행 모두 지우기(승인 행이 있으면 delete_row가 거부)."""
    from app.a1_history.rows import service as rows

    shipper_id, parent, kids = _set(row_id)
    for k in [*kids, parent]:
        rows.delete_row(k)
    store.set_off(shipper_id, parent, False)
    return {"removed": len(kids) + 1}


def merge_leftovers(shipper_id: str) -> int:
    """세트 나누기 스위치가 꺼져 있는데 예전에 나눈 짝 행이 남아 있으면 원래 행 하나로 합친다(SAMC 답 12/10:
    세트는 행을 나누지 않고 실적접수번호 칸 안에서 구분마다 한 줄). 담당자가 고친 값이 있거나 승인된 짝 행은 그대로 둔다.
    합친 세트 수를 돌려준다."""
    from app.a3_judge.spec_split.service import SETTING_KEY
    from app.a4_settings.engine.service import get_rules

    if bool(getattr(get_rules(shipper_id), SETTING_KEY, False)):
        return 0
    kids: dict[str, list] = {}
    for r in work_db.list_rows(shipper_id):
        if r.parent_row_id:
            kids.setdefault(r.parent_row_id, []).append(r)
    n = 0
    for parent, rows_ in kids.items():
        if any(k.locked or any(c.final_value is not None for c in k.cells.values()) for k in rows_):
            continue
        merge(parent)
        n += 1
    return n
