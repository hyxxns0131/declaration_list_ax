"""한번 만든 품목사항 목록(프로그램 안 저장·삭제, 12/07 LSY).
저장하는 것은 '어느 신고건의 어느 행'과 이름뿐이다 — 칸 값은 열 때 검역이력에서 다시 읽는다(담당자가 고친 값이 그대로 보이게).
파일: DATA_DIR/item_sheets/saved.json (git 제외). 지우면 목록에서만 빠지고 검역이력·구글 시트는 그대로."""

import json
import uuid
from datetime import date, datetime
from pathlib import Path

from app.a3_judge.item_sheet.bulk import _declarations, _safe
from app.core.config import get_settings


def _path() -> Path:
    return get_settings().data_path / "item_sheets" / "saved.json"


def _load() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    try:
        got = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    return got if isinstance(got, list) else []


def _save(items: list[dict]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")


def _shipper_label(shipper_id: str) -> str:
    """'A' → 'A사'(가명). 이미 '사'로 끝나면 그대로."""
    s = _safe(shipper_id, 20)
    return s if s.endswith("사") else f"{s}사"


def make_name(shipper_id: str, declaration_id: str, today: date | None = None) -> str:
    """품목사항_A사_신고건3_<모선>_<제조업소>_<YYYYMMDD>. 신고건을 못 찾으면 번호 없이."""
    day = f"{(today or date.today()):%Y%m%d}"
    for no, d, _rows in _declarations(shipper_id):
        if d.declaration_id == declaration_id:
            vessel = d.key.vessel_key.replace("모선명:", "")
            parts = [f"신고건{no}", _safe(vessel), _safe(d.key.factory_code)]
            return "_".join(["품목사항", _shipper_label(shipper_id), *[p for p in parts if p], day])
    return f"품목사항_{_shipper_label(shipper_id)}_{day}"


def list_saved(shipper_id: str) -> list[dict]:
    """새것부터."""
    items = [x for x in _load() if x.get("shipper_id") == shipper_id]
    return sorted(items, key=lambda x: str(x.get("saved_at", "")), reverse=True)


def save(shipper_id: str, declaration_id: str, row_ids: list[str]) -> dict:
    """같은 신고건·같은 행이면 새로 쌓지 않고 저장 시각·이름만 바꾼다."""
    items = _load()
    now = datetime.now().isoformat(timespec="seconds")
    name = make_name(shipper_id, declaration_id)
    for x in items:
        if (
            x.get("shipper_id") == shipper_id
            and x.get("declaration_id") == declaration_id
            and x.get("row_ids") == row_ids
        ):
            x.update(saved_at=now, name=name)
            _save(items)
            return x
    item = {
        "id": uuid.uuid4().hex[:12],
        "shipper_id": shipper_id,
        "declaration_id": declaration_id,
        "row_ids": row_ids,
        "name": name,
        "saved_at": now,
    }
    items.append(item)
    _save(items)
    return item


def delete(item_id: str) -> bool:
    items = _load()
    left = [x for x in items if x.get("id") != item_id]
    if len(left) == len(items):
        return False
    _save(left)
    return True
