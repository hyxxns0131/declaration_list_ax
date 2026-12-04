"""탭 4를 열 때 '바뀐 게 있을 때만' 다시 판단(12/01 LSY). 담당: LSY [신규]

판단에 쓰는 것(검역이력 행, 실적·제품 등록, 화주 설정, 저장한 라벨 결과, 오늘 날짜 — 실적 만료가 날짜로 바뀜)을
한 줄 지문(sha256)으로 만들어, 지난 판단 뒤의 지문과 같으면 다시 판단하지 않는다.
지문은 DATA_DIR/judge_state.json에 화주별로 둔다(PC 안, git 제외). 판단 결과는 바꾸지 않는다.
"""

import hashlib
import json
from datetime import date

from app.a4_settings.engine.service import get_rules
from app.core.config import get_settings
from app.core.storage import work_db, work_db_more


def _code_stamp() -> list[tuple[str, int, int]]:
    """a3_judge 판단 코드 파일들의 (이름, 크기, 수정 시각). 테스트 파일은 뺀다."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    return sorted(
        (str(p.relative_to(root)), p.stat().st_size, p.stat().st_mtime_ns)
        for p in root.rglob("*.py")
        if "tests" not in p.parts
    )


def fingerprint(shipper_id: str) -> str:
    h = hashlib.sha256()

    def add(obj: object) -> None:
        h.update(json.dumps(obj, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8"))

    add(date.today().isoformat())
    add(_code_stamp())  # 판단 코드가 바뀌면(git pull 등) 같은 자료라도 다시 판단(12/04)
    add([r.model_dump(mode="json") for r in work_db.list_rows(shipper_id)])
    add([(rec.model_dump(mode="json"), sid) for rec, sid in work_db_more.list_records(shipper_id)])
    add(work_db_more.list_products(shipper_id))
    add(get_rules(shipper_id).model_dump(mode="json"))
    labels = get_settings().data_path / "label_reads" / shipper_id
    if labels.exists():
        add(sorted((p.name, p.stat().st_mtime_ns) for p in labels.glob("*.json")))
    return h.hexdigest()


def _path():
    return get_settings().data_path / "judge_state.json"


def _load() -> dict:
    try:
        return json.loads(_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def unchanged(shipper_id: str) -> bool:
    return _load().get(shipper_id) == fingerprint(shipper_id)


def remember(shipper_id: str) -> None:
    data = _load()
    data[shipper_id] = fingerprint(shipper_id)
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
