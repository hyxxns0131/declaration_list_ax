"""성적서에 없는 시험 항목(예: 비소)을 담당자가 직접 넣은 값. 담당: LSY [신규] (12/09 LSY 결정)

탭 2 성적서 기록(a2_registry)은 고치지 않고, 판단에 쓸 보충값만 따로 둔다.
저장: 내 PC 로컬 DATA_DIR/manual_report_items/{화주}.json (git 제외)
  {"실적번호|재질": {"비소": {"limit": 0.05, "result": "0.00", "memo": "...", "at": "..."}}}
"""

import json
import re
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from app.core.config import get_settings


class ManualItem(BaseModel):
    limit: float
    result: str = ""
    memo: str = ""
    at: str = ""


def _path(shipper_id: str) -> Path:
    safe = re.sub(r"[^0-9A-Za-z가-힣._-]", "_", shipper_id or "")[:40] or "_"
    return get_settings().data_path / "manual_report_items" / f"{safe}.json"


def _key(record_no: str, material: str) -> str:
    return f"{record_no}|{material}"


def load_all(shipper_id: str) -> dict[str, dict[str, ManualItem]]:
    p = _path(shipper_id)
    if not p.exists():
        return {}
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {k: {i: ManualItem(**v) for i, v in items.items()} for k, items in raw.items()}


def items_for(shipper_id: str, record_no: str, material: str) -> dict[str, ManualItem]:
    return load_all(shipper_id).get(_key(record_no, material), {})


def _save(shipper_id: str, data: dict[str, dict[str, ManualItem]]) -> None:
    p = _path(shipper_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    body = {k: {i: v.model_dump() for i, v in items.items()} for k, items in data.items() if items}
    p.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")


def put(shipper_id: str, record_no: str, material: str, item: str, value: ManualItem) -> None:
    data = load_all(shipper_id)
    value.at = value.at or datetime.now().isoformat(timespec="seconds")
    data.setdefault(_key(record_no, material), {})[item] = value
    _save(shipper_id, data)


def remove(shipper_id: str, record_no: str, material: str, item: str) -> bool:
    """사람이 넣은 보충값만 지운다(성적서 원본·탭 2 기록은 그대로)."""
    data = load_all(shipper_id)
    got = data.get(_key(record_no, material), {}).pop(item, None)
    if got is not None:
        _save(shipper_id, data)
    return got is not None
