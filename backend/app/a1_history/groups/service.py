"""③ 완성된 검역 리스트에서 신고건을 사람이 고치기: 옮기기·새 신고건으로 나누기·합치기·되돌리기 (HS 결정 11/30). 담당: KHS [신규]

- 사람이 정한 신고건은 행의 group_override에 남긴다(final_value와 같은 성격). 자동 묶기(LSY grouping.recompute)가
  다시 돌아도 이 모듈의 recompute가 그 결과 위에 사람 결정을 다시 얹는다 → 덮어쓰지 않는다.
- 같은 group_override를 가진 행 = 한 신고건(번호 = 그 값). 키(모선·제조업소·재질)가 섞이면 막지 않고 경고만 단다.
- 승인된 행은 옮기지 않는다. 되돌리기 = group_override를 지우고 자동 묶기로.
- LSY 변경 요청: grouping.split.group_rows가 row.group_override를 먼저 보고 그 값으로 묶으면 이 덧씌우기가 필요 없다.
- 규칙 기간(AGENTS 5-6, JUJ 요청 ③ 12/04): 규칙 기간이 다른 행은 한 신고건으로 옮기거나 합치지 않는다(409).
  이전 기간 행만으로 된 사람이 정한 신고건은 저장된 그대로 둔다(새 규칙으로 키·실적을 다시 계산하지 않음).
"""

import re

from app.a3_judge.grouping.service import declarations_for
from app.a3_judge.grouping.service import recompute as auto_recompute
from app.a4_settings.engine.service import period_key, split_by_period
from app.core.errors import AppError
from app.core.schema.declaration import Declaration, DeclarationKey
from app.core.schema.history import HistoryRow
from app.core.storage import local_db, work_db, work_db_more

W_MANUAL = "수동 조정: 담당자가 정한 신고건"
W_MIXED = "수동 조정: 모선·제조업소·재질이 다른 행이 섞임 — 신청 전 확인 필요"
E_MIXED_PERIOD = (
    "규칙 기간이 다른 행은 한 신고건으로 묶을 수 없습니다"
    " — 기업 설정을 바꾸기 전 행과 바꾼 뒤 행입니다(AGENTS 5-6)."
)
_NUM = re.compile(r"-D(\d+)$")


def _num(did: str) -> int:
    m = _NUM.search(did or "")
    return int(m.group(1)) if m else 0


def apply_overrides(shipper_id: str) -> list[Declaration]:
    """저장된 자동 신고건 위에 사람이 정한 신고건을 얹어 다시 저장한다."""
    rows = work_db.list_rows(shipper_id)
    pinned: dict[str, list[HistoryRow]] = {}
    for r in rows:
        if r.group_override and r.status != "승인":
            pinned.setdefault(r.group_override, []).append(r)
    decls = work_db_more.list_declarations(shipper_id)
    if not pinned:
        return decls
    # 이전 규칙 기간 행만으로 된, 이미 저장된 사람이 정한 신고건 → 저장된 그대로 둔다(JUJ 요청 ③)
    _cur, old = split_by_period(shipper_id, rows)
    old_ids = {r.row_id for r in old}
    saved = {d.declaration_id: d for d in decls}
    frozen = {
        did
        for did, rs in pinned.items()
        if did in saved
        and all(r.row_id in old_ids for r in rs)
        and {r.row_id for r in rs} <= set(saved[did].row_ids)
    }
    moved = {r.row_id for rs in pinned.values() for r in rs}
    out: list[Declaration] = []
    for d in decls:
        if d.declaration_id in frozen:
            out.append(d)
            continue
        if d.declaration_id in pinned:
            continue  # 사람이 정한 번호는 아래에서 새로 만든다
        keep = [rid for rid in d.row_ids if rid not in moved]
        if keep:
            out.append(d.model_copy(update={"row_ids": keep}))
    for did, rs in pinned.items():
        if did in frozen:
            continue
        auto = declarations_for(shipper_id, rs)  # 키·실적·반입일 계산은 LSY 함수 그대로
        first = auto[0] if auto else None
        keys = {(a.key.vessel_key, a.key.factory_code, a.key.material) for a in auto}
        warnings = [W_MANUAL] + ([W_MIXED] if len(keys) > 1 else [])
        for a in auto:
            warnings += [w for w in a.warnings if w not in warnings]
        arrivals = [a.arrival_date for a in auto if a.arrival_date]
        out.append(
            Declaration(
                declaration_id=did,
                shipper_id=shipper_id,
                key=first.key if first else DeclarationKey(),
                row_ids=[r.row_id for r in rs],
                record_nos=list(dict.fromkeys(n for a in auto for n in a.record_nos)),
                arrival_date=max(arrivals) if arrivals else None,
                warnings=warnings,
                manual=True,
            )
        )
    out.sort(key=lambda d: _num(d.declaration_id))
    by_row = {rid: d.declaration_id for d in out for rid in d.row_ids}
    changed = []
    for r in rows:
        if r.status == "승인":
            continue
        new = by_row.get(r.row_id)
        if r.declaration_id != new:
            r.declaration_id = new
            changed.append(r)
    work_db.save_rows(changed)
    work_db_more.save_declarations(shipper_id, out)
    return out


def recompute(shipper_id: str) -> list[Declaration]:
    """자동 묶기(LSY) 다음에 사람 결정을 얹는다. a1_history는 이 함수만 부른다."""
    auto_recompute(shipper_id)
    return apply_overrides(shipper_id)


def _rows(shipper_id: str, row_ids: list[str]) -> list[HistoryRow]:
    if not row_ids:
        raise AppError("invalid_input", "옮길 행을 골라 주세요.")
    rows = work_db.get_rows(row_ids)
    if len(rows) != len(set(row_ids)) or any(r.shipper_id != shipper_id for r in rows):
        raise AppError("not_found", "행을 찾지 못했습니다. 새로고침 후 다시 해 주세요.", 404)
    if any(r.locked for r in rows):
        raise AppError("locked", "승인된 행은 신고건을 바꿀 수 없습니다.", 409)
    return rows


def _next_id(shipper_id: str) -> str:
    used = [_num(d.declaration_id) for d in work_db_more.list_declarations(shipper_id)]
    used += [_num(r.group_override or "") for r in work_db.list_rows(shipper_id)]
    return f"{shipper_id}-D{max(used + [0]) + 1:03d}"


def _check_one_period(rows: list[HistoryRow]) -> None:
    if len({period_key(r) for r in rows}) > 1:
        raise AppError("mixed_period", E_MIXED_PERIOD, 409)


def move(shipper_id: str, row_ids: list[str], target: str) -> dict:
    """행들을 target 신고건으로 옮긴다. target='new'면 새 신고건으로 나눈다."""
    rows = _rows(shipper_id, row_ids)
    if target == "new":
        target = _next_id(shipper_id)
    else:
        known = {d.declaration_id for d in work_db_more.list_declarations(shipper_id)}
        if target not in known:
            raise AppError("not_found", f"신고건 {target}을 찾지 못했습니다.", 404)
        # 옮겨 갈 신고건의 원래 행도 함께 고정한다(자동 묶기가 다시 갈라놓지 않게)
        others = [
            r
            for r in work_db.list_rows(shipper_id)
            if r.declaration_id == target and not r.group_override and not r.locked
        ]
        rows += others
        # 옮겨 갈 신고건에 이미 있는 행(사람이 정한 행 포함)과 규칙 기간이 같아야 한다
        members = [
            r
            for r in work_db.list_rows(shipper_id)
            if r.declaration_id == target or r.group_override == target
        ]
        _check_one_period(rows + members)
    _check_one_period(rows)
    for r in rows:
        r.group_override = target
        r.group_note = f"MANUAL: 담당자가 신고건 {target}(으)로 정함"
    work_db.save_rows(rows)
    local_db.audit("group_move", shipper_id, f"rows={len(row_ids)} target={target}")
    recompute(shipper_id)
    return {"declaration_id": target, "rows": len(row_ids)}


def merge(shipper_id: str, from_id: str, into_id: str) -> dict:
    """from_id 신고건의 행을 모두 into_id로 합친다."""
    if from_id == into_id:
        raise AppError("invalid_input", "같은 신고건끼리는 합칠 수 없습니다.")
    ids = [r.row_id for r in work_db.list_rows(shipper_id) if r.declaration_id == from_id]
    if not ids:
        raise AppError("not_found", f"신고건 {from_id}을 찾지 못했습니다.", 404)
    return move(shipper_id, ids, into_id)


def undo(shipper_id: str, row_ids: list[str] | None = None, declaration_id: str = "") -> dict:
    """사람이 정한 신고건을 지우고 자동 묶기로 되돌린다(행 또는 신고건 단위)."""
    rows = work_db.list_rows(shipper_id)
    if declaration_id:
        target = [r for r in rows if r.group_override == declaration_id]
    else:
        target = [r for r in rows if r.row_id in set(row_ids or []) and r.group_override]
    for r in target:
        r.group_override = None
        r.group_note = ""
    work_db.save_rows(target)
    local_db.audit("group_undo", shipper_id, f"rows={len(target)}")
    recompute(shipper_id)
    return {"rows": len(target)}


def restore(shipper_id: str, groups: dict[str, str | None]) -> dict:
    """묶음 되돌리기(12/11 LSY, PM 임시 권한): 하기 전 묶음(행 → 사람이 정한 신고건 번호, 없으면 자동)을
    한 번에 다시 얹고 자동 묶기는 1번만 돈다. 전에는 화면이 신고건마다 옮기기를 따로 불러 묶기가 여러 번 돌아 느렸다.
    승인 행은 건드리지 않는다. 이미 하기 전 상태였던 묶음이라 규칙 기간 검사는 하지 않는다."""
    rows = work_db.get_rows(list(groups))
    changed = []
    for r in rows:
        if r.shipper_id != shipper_id or r.locked:
            continue
        g = groups.get(r.row_id) or None
        if r.group_override == g:
            continue
        r.group_override = g
        r.group_note = f"MANUAL: 담당자가 신고건 {g}(으)로 정함" if g else ""
        changed.append(r)
    if changed:
        work_db.save_rows(changed)
        local_db.audit("group_restore", shipper_id, f"rows={len(changed)}")
        recompute(shipper_id)
    return {"rows": len(changed)}
