"""신고건 나누기 공개 함수. 담당: LSY [개선] A3-4

- declarations_for: 행 → 신고건(순수 계산)
- recompute: 화주의 전체 행으로 신고건을 다시 계산해 저장하고, 각 행의 declaration_id·상태를 맞춘다.
  반입일이 들어온 묶음만 '신청 전'(RULES 11-3, arrival.py). 승인 행은 바꾸지 않는다.
  신고건 번호는 이전 계산과 맞춰 이어받는다(regroup.py) → 고친 행만 옮겨 가고 다른 신고건 번호는 그대로.
- 담당자가 정한 신고건(행의 group_override, KHS ③ 옮기기·나누기·합치기)은 자동으로 묶지 않고 그대로 둔다.
  그 번호는 자동 묶음에 주지 않는다. 사람 신고건 자체는 a1_history.groups.apply_overrides가 다시 만든다(12/01).
"""

from app.a3_judge.grouping.arrival import arrival_status
from app.a3_judge.grouping.regroup import _num, keep_ids
from app.a3_judge.grouping.split import group_rows
from app.a4_settings.engine.service import get_rules
from app.core.schema.declaration import Declaration
from app.core.schema.history import HistoryRow
from app.core.schema.shipper import ShipperSettings
from app.core.storage import work_db, work_db_more


def declarations_for(
    shipper_id: str, rows: list[HistoryRow], settings: ShipperSettings | None = None
) -> list[Declaration]:
    return group_rows(rows, settings or get_rules(shipper_id))


def recompute(shipper_id: str) -> list[Declaration]:
    rows = work_db.list_rows(shipper_id)
    active = [r for r in rows if r.status != "승인"]
    pinned = {r.row_id: r.group_override for r in active if r.group_override}
    reserved = set(pinned.values())
    saved = work_db_more.list_declarations(shipper_id)
    # 사람이 정한 신고건은 그대로 남긴다(행 목록은 지금도 고정된 행만)
    manual = [
        d.model_copy(
            update={"row_ids": [x for x in d.row_ids if pinned.get(x) == d.declaration_id]}
        )
        for d in saved
        if d.declaration_id in reserved
    ]
    manual = [d for d in manual if d.row_ids]
    auto = keep_ids(
        saved,
        declarations_for(shipper_id, [r for r in active if r.row_id not in pinned]),
        shipper_id,
        reserved,
    )
    decls = sorted(auto + manual, key=lambda d: _num(d.declaration_id))
    by_row = {rid: d for d in decls for rid in d.row_ids}
    changed: list[HistoryRow] = []
    for r in active:
        if r.row_id in pinned:
            continue  # 담당자가 정한 신고건 번호는 건드리지 않는다
        d = by_row.get(r.row_id)
        new_id = d.declaration_id if d else None
        before = (r.declaration_id, r.status)
        r.declaration_id = new_id
        r.refresh_status()
        r.status = arrival_status(r.status, d.arrival_date if d else None)
        if (r.declaration_id, r.status) != before:
            changed.append(r)
    work_db.save_rows(changed)
    work_db_more.save_declarations(shipper_id, decls)
    return decls
