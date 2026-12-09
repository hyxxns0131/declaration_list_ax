"""세트 나누기 '하나로 합치기'를 고른 행 기억(12/09 LSY). 다시 판단해도 다시 나누지 않게.
PC 안 DATA_DIR/spec_split_off.json: {화주 id: [원래 행 id, ...]}. 담당: LSY"""

import json
from pathlib import Path

from app.core.config import get_settings


def _path() -> Path:
    return get_settings().data_path / "spec_split_off.json"


def _load() -> dict[str, list[str]]:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def is_off(shipper_id: str, row_id: str) -> bool:
    return row_id in _load().get(shipper_id, [])


def set_off(shipper_id: str, row_id: str, off: bool = True) -> None:
    data = _load()
    ids = [i for i in data.get(shipper_id, []) if i != row_id]
    if off:
        ids.append(row_id)
    data[shipper_id] = ids
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
