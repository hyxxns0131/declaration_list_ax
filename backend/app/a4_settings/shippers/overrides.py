"""화면에서 저장한 화주 설정·신규 화주 저장. 담당: JUJ [개선] A4-1 (팀 협의 11/30)

- 위치: DATA_DIR/shipper_settings.json (data/는 git 제외). 저장소의 rules/*.json은 기본값으로 읽기만 한다
  (화면 저장·신규 등록·삭제가 저장소 파일을 바꾸지 않게 — 팀원 테스트 변경이 PR에 섞이던 문제).
- 규칙 값은 3단으로 합친다(engine.get_rules):
  rules/default.json → rules/shippers/<id>.json(기본 화주 A·B) → 여기 values(화면 저장 값)
- 형식: {"version": 1, "shippers": {<id>: {"values": {...기본과 다른 키만}, "saved_at": ...,
         "created": true(화면에서 추가한 화주만), "display_name": "C사"(신규 화주만),
         "deleted": true, "deleted_at": ...(삭제한 화주: 항목은 남기고 표시만 — 되살리기·감사용),
         "rules_since": "...+09:00"(지금 규칙이 적용되기 시작한 시각 = 규칙이 실제로 바뀐 저장 시각.
         규칙 버전 기록의 valid_from, AGENTS 5-6)}}}
- 실제 화주명·통관고유부호·mask_names는 여기에 두지 않는다(부호는 등록부, 가릴 이름은 DATA_DIR/mask_names.json).
- 쓰기: 같은 폴더 임시 파일 → fsync → os.replace. 바꾸는 쪽은 registry.locked() 안에서 부른다.
"""

import json
import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import TypeVar

from app.core.config import get_settings

FILE_NAME = "shipper_settings.json"

T = TypeVar("T")


def retry_permission(fn: Callable[[], T], tries: int = 20, wait: float = 0.05) -> T:
    """Windows: 다른 스레드가 파일을 교체(os.replace)하는 순간 읽기·교체가 PermissionError를 낼 수 있다.
    잠깐(약 1초까지) 다시 시도하고, 마지막 시도도 실패하면 원래 오류를 그대로 낸다."""
    for _ in range(tries - 1):
        try:
            return fn()
        except PermissionError:
            time.sleep(wait)
    return fn()


def path() -> Path:
    return get_settings().data_path / FILE_NAME


def empty() -> dict:
    return {"version": 1, "shippers": {}}


def load() -> dict:
    p = path()
    if not p.exists():
        return empty()
    data = json.loads(retry_permission(lambda: p.read_text(encoding="utf-8")))
    data.setdefault("version", 1)
    data.setdefault("shippers", {})
    return data


def entry(shipper_id: str) -> dict | None:
    """한 화주의 저장 항목(없으면 None)."""
    e = load()["shippers"].get(shipper_id)
    return e if isinstance(e, dict) else None


def created_ids() -> list[str]:
    """화면에서 추가한(저장소 파일이 없는) 화주 id. 삭제 표시된 화주는 뺀다."""
    shippers = load()["shippers"]
    return sorted(
        sid
        for sid, e in shippers.items()
        if isinstance(e, dict) and e.get("created") and not e.get("deleted")
    )


def deleted_ids() -> set[str]:
    """삭제 표시된 화주 id. 저장소 파일을 지우거나 옮기지 않고 여기 표시로만 삭제한다(팀 협의 11/30)."""
    shippers = load()["shippers"]
    return {sid for sid, e in shippers.items() if isinstance(e, dict) and e.get("deleted")}


def save(data: dict) -> None:
    """원자적 쓰기: 임시 파일에 다 쓰고 fsync 한 뒤 교체한다. 호출하는 쪽이 registry.locked() 안에서 부른다."""
    p = path()
    fd, tmp = tempfile.mkstemp(prefix=".shipper_settings.", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2, sort_keys=True)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        retry_permission(lambda: os.replace(tmp, p))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
