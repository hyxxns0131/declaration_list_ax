"""검역이력 구글 시트 ↔ 프로그램 양방향(12/12 SAMC 피드백). 담당: LSY [신규]

충돌 안 나게(12/12 LSY 결정):
- 행은 시트 맨 끝 숨긴 열 '행 id'로 찾는다(시트에서 정렬·줄 이동해도 안 섞임).
- 칸마다 '마지막으로 맞춘 값'(base, PC의 history_sheets.json)을 기억하고 세 값을 비교한다.
  시트만 바뀜 → 프로그램 확정 값(근거 MANUAL ref=sheet) / 프로그램만 바뀜 → 다음 반영 때 시트에 씀 /
  둘 다 다르게 바뀜 → 아무것도 덮지 않고 프로그램 칸에 '충돌 · 확인 필요' 메모(시트 값 남김) → 담당자가 고름.
- 시트에서 추가한 행(id 없음) → 프로그램에 '직접 추가' 행. 시트에서 지운 행 → 바로 지우지 않고
  DATA_DIR/sheet_deleted_rows.json에 행 전체를 보관한 뒤 지운다(되돌리기 가능, '함부로 지우지 않기').
- 계산 칸(가격(USD)·환율)·승인 행은 시트에서 고쳐도 가져오지 않는다.
"""

import json
import re
from datetime import datetime

from app.core.config import get_settings
from app.core.schema.history import C_CARTONS, C_NET, C_PRICE, C_QTY, HistoryRow

ID_HEAD = "행 id(지우지 마세요)"
SHEET_NOTE = "MANUAL: 구글 시트에서 수정"
MAX_DELETE_SHARE = 0.3  # 한 번에 이보다 많이 지워졌으면(30%) 실수로 보고 지우지 않는다(행이 통째로 사라지는 것 막기)
CONFLICT = "충돌 · 확인 필요"
COMPUTED = {"가격(USD)", "USD 환율", "CI 통화 환율"}  # a1_history/rows/service.COMPUTED와 같음
NUMBER_COLS = {C_PRICE, C_QTY, C_CARTONS, C_NET}


def base_of(sheet: list[list[object]]) -> dict:
    """시트에 쓴 값(sheet_values 결과) → base {cols, rows: {id: [칸 글자]}} (순수 함수)."""
    if len(sheet) < 2:
        return {"cols": [], "rows": {}}
    cols = [str(c) for c in sheet[1][1:-1]]
    rows = {}
    for v in sheet[2:]:
        if v and v[-1]:
            rows[str(v[-1])] = ["" if x is None else str(x) for x in v[1:-1]]
    return {"cols": cols, "rows": rows}


def _cell(row: list[object], i: int) -> str:
    return "" if i >= len(row) or row[i] is None else str(row[i]).strip()


def diff(base: dict, got: list[list[object]], now_rows: dict[str, list[str]]) -> dict:
    """세 값 비교(순수 함수). got = 시트 2행(머리글)부터, now_rows = 지금 프로그램 값(base와 같은 모양).
    {edits: [(id, 열, 시트 값)], conflicts: [(id, 열, 시트 값)], added: [{열: 값}], deleted: [id]}"""
    out: dict = {"edits": [], "conflicts": [], "added": [], "deleted": []}
    cols = base.get("cols") or []
    old = base.get("rows") or {}
    if not cols or not got:
        return out
    head = [str(h).strip() for h in got[0]]
    if not head or head[-1] != ID_HEAD:
        return out  # 행 id 열이 없거나 옮겨짐 → 어느 행인지 모르므로 아무것도 안 함
    idx = {c: head.index(c) for c in cols if c in head}
    id_i = len(head) - 1
    seen: set[str] = set()
    for r in got[1:]:
        rid = _cell(r, id_i)
        vals = {c: _cell(r, i) for c, i in idx.items()}
        if not rid:
            if any(vals.values()):
                out["added"].append({c: v for c, v in vals.items() if v and c not in COMPUTED})
            continue
        if rid not in old:
            continue  # 모르는 id(다른 시트에서 복사 등): 건드리지 않음
        seen.add(rid)
        for k, c in enumerate(cols):
            if c not in idx or c in COMPUTED:
                continue
            s, b = vals[c], old[rid][k] if k < len(old[rid]) else ""
            p = (now_rows.get(rid) or [""] * len(cols))[k] if rid in now_rows else b
            if s == b or s == p:
                continue
            (out["edits"] if p == b else out["conflicts"]).append((rid, c, s))
    gone = [rid for rid in old if rid not in seen and rid in now_rows]
    if len(gone) <= max(1, int(len(old) * MAX_DELETE_SHARE)):
        out["deleted"] = gone
    else:
        out["too_many_deleted"] = len(gone)
    return out


def to_value(col: str, text: str) -> object:
    """시트 글자 → 저장 값. 숫자 칸은 쉼표를 떼고 숫자로(못 바꾸면 글자 그대로)."""
    if col in NUMBER_COLS and text:
        try:
            f = float(re.sub(r"[,\s]", "", text))
            return int(f) if f.is_integer() else f
        except ValueError:
            return text
    return text


def _deleted_path():
    return get_settings().data_path / "sheet_deleted_rows.json"


def _keep_deleted(row: HistoryRow) -> None:
    p = _deleted_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = []
    data.append(
        {"at": datetime.now().strftime("%Y-%m-%d %H:%M"), "row": row.model_dump(mode="json")}
    )
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def deleted_rows(shipper_id: str) -> list[dict]:
    """시트에서 지워 보관한 행 [{at, row}] (화면의 되돌리기용)."""
    try:
        data = json.loads(_deleted_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return [d for d in data if d.get("row", {}).get("shipper_id") == shipper_id]


def restore_deleted(shipper_id: str, row_id: str) -> dict:
    """[되돌리기] 시트에서 지워 보관한 행을 프로그램에 다시 넣고 보관 목록에서 뺀다.
    다음 시트 맞추기 때 시트에도 다시 쓰인다(기준 사본에 없는 id라 다시 지워지지 않음)."""
    from app.a1_history.rows import service as rows
    from app.core.errors import AppError

    p = _deleted_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = []
    hit = next(
        (
            d
            for d in data
            if d.get("row", {}).get("shipper_id") == shipper_id
            and d.get("row", {}).get("row_id") == row_id
        ),
        None,
    )
    if hit is None:
        raise AppError("not_found", "보관된 지운 행이 없습니다.", 404)
    rows.restore_row(HistoryRow.model_validate(hit["row"]))
    data.remove(hit)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"ok": True, "row_id": row_id}


def apply(shipper_id: str, d: dict) -> dict:
    """diff 결과를 프로그램에 반영. {edits, conflicts, added, deleted, skipped} 개수."""
    from app.a1_history.rows import service as rows
    from app.core.errors import AppError
    from app.core.schema.fields import Evidence
    from app.core.storage import work_db

    n = {"edits": 0, "conflicts": 0, "added": 0, "deleted": 0, "skipped": 0}
    for rid, col, text in d["edits"]:
        try:
            rows.patch_cell(rid, col, to_value(col, text) if text else None, None, clear=not text)
        except AppError:
            n["skipped"] += 1  # 승인 행·계산 칸 등
            continue
        row = work_db.get_row(rid)
        if row and (cell := row.cells.get(col)) and cell.final_value is not None:
            cell.evidence = [e for e in cell.evidence if e.source != "MANUAL"] + [
                Evidence(
                    source="MANUAL",
                    ref="sheet",
                    note=f"{SHEET_NOTE} ({datetime.now():%Y-%m-%d %H:%M})",
                )
            ]
            work_db.save_rows([row])
        n["edits"] += 1
    for rid, col, text in d["conflicts"]:
        row = work_db.get_row(rid)
        if not row or row.locked:
            n["skipped"] += 1
            continue
        cell = row.cells.get(col)
        if cell is None:
            continue
        cell.flag = "need_check"
        cell.memo = (
            f"{CONFLICT}: 구글 시트 값 '{text}' — 프로그램과 시트를 둘 다 고침, 하나를 골라 입력"
        )
        work_db.save_rows([row])
        n["conflicts"] += 1
    for vals in d["added"]:
        try:
            rows.create_manual_row(
                shipper_id,
                str(vals.get("B/L Number", "")),
                {c: to_value(c, v) for c, v in vals.items()},
            )
            n["added"] += 1
        except AppError:
            n["skipped"] += 1
    for rid in d["deleted"]:
        row = work_db.get_row(rid)
        if not row or row.locked:
            n["skipped"] += 1  # 승인 행은 지우지 않음 → 다음 반영 때 시트에 다시 나옴
            continue
        _keep_deleted(row)
        try:
            rows.delete_row(rid)
            n["deleted"] += 1
        except AppError:
            n["skipped"] += 1
    return n


def sheet_edited(row: HistoryRow, col: str) -> bool:
    cell = row.cells.get(col)
    return bool(
        cell
        and cell.final_value is not None
        and any(e.source == "MANUAL" and e.ref == "sheet" for e in cell.evidence)
    )
