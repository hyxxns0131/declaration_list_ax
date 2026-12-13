"""실적번호 폴더(B사) 안에서 담당자가 '이 모델 자료'로 고른 파일 기억. 담당: LSY [신규] (12/02)

B사 자료 폴더는 실적접수번호로 되어 있고 파일 이름이 제각각이라 이름으로 모델을 확정할 수 없다.
담당자가 한 번 고르면 화주·모델별로 드라이브 파일 id만 기억한다(DATA_DIR/photo_memory/{화주}.json, PC 안).
파일 이름·내용은 저장하지 않는다. 재질·실적은 바꾸지 않는다.
"""

import json
import re

from app.core.config import get_settings


def _safe(text: str) -> str:
    return re.sub(r"[^0-9A-Za-z가-힣._-]", "_", text or "")[:40] or "_"


def _path(shipper_id: str):
    return get_settings().data_path / "photo_memory" / f"{_safe(shipper_id)}.json"


def _load(shipper_id: str) -> dict[str, list[str]]:
    try:
        return json.loads(_path(shipper_id).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _key(model: str) -> str:
    return re.sub(r"\s+", "", model or "").upper()


def recall(shipper_id: str, model: str) -> list[str]:
    return list(_load(shipper_id).get(_key(model), []))


def toggle(shipper_id: str, model: str, file_id: str, keep: bool) -> list[str]:
    """keep=True면 기억, False면 빼기. 결과 목록을 돌려준다."""
    data = _load(shipper_id)
    ids = [i for i in data.get(_key(model), []) if i != file_id]
    if keep:
        ids.append(file_id)
    if ids:
        data[_key(model)] = ids
    else:
        data.pop(_key(model), None)
    p = _path(shipper_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return ids


# 찾은 모델 자료 폴더 위치(12/08 LSY): 화주·(모델|실적번호)별 드라이브 폴더 id·이름·경로만. 다음엔 찾지 않고 바로 연다
FOLDERS = "@folders"


def recall_folder(shipper_id: str, key: str) -> dict | None:
    got = _load(shipper_id).get(FOLDERS)
    hit = got.get(_key(key)) if isinstance(got, dict) else None
    return hit if isinstance(hit, dict) and hit.get("id") else None


def remember_folder(shipper_id: str, key: str, where: dict) -> None:
    data: dict = _load(shipper_id)
    folders = data.get(FOLDERS) if isinstance(data.get(FOLDERS), dict) else {}
    folders[_key(key)] = where
    data[FOLDERS] = folders
    p = _path(shipper_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
