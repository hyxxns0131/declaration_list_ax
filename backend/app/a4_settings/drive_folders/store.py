"""화주별 드라이브 폴더 연결 저장. 담당: JUJ [신규] A4-1 (팀 협의 11/30)

- 위치: DATA_DIR/shipper_drive_folders.json (data/는 git 제외, .gitignore 18행). 공개 저장소에 올리지 않는다.
- 내용: 화주 id → {folder_id, label(가명, 예: A기업), saved_at}. 실제 화주명·원래 폴더 이름은 저장하지 않는다.
- folder_id는 이 파일에만 둔다. API 응답·로그·오류 문구·규칙 파일(rules/*.json)에 쓰지 않는다.
- 쓰기: 같은 폴더 임시 파일 → fsync → os.replace. 잠금은 화주 등록부와 같은 registry.locked()를 쓴다.
"""

import json
import os
import tempfile
from pathlib import Path

from app.a4_settings.shippers.overrides import retry_permission
from app.core.config import get_settings

FILE_NAME = "shipper_drive_folders.json"


def path() -> Path:
    return get_settings().data_path / FILE_NAME


def empty() -> dict:
    return {"version": 1, "folders": {}}


def load() -> dict:
    p = path()
    if not p.exists():
        return empty()
    data = json.loads(retry_permission(lambda: p.read_text(encoding="utf-8")))
    data.setdefault("version", 1)
    data.setdefault("folders", {})
    return data


def save(data: dict) -> None:
    """원자적 쓰기: 임시 파일에 다 쓰고 fsync 한 뒤 교체한다. 호출하는 쪽이 registry.locked() 안에서 부른다."""
    p = path()
    fd, tmp = tempfile.mkstemp(prefix=".shipper_drive_folders.", suffix=".tmp", dir=p.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        retry_permission(lambda: os.replace(tmp, p))
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
