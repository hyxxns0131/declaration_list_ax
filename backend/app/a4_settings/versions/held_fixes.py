"""PC 보관 기록의 마지막 날 수정 줄. 담당: JUJ (HS 결정 12/04: 고칠 때는 지우지 않고 수정 한 줄 추가)

Supabase 버전은 core(KHS) fix_valid_to가 kind='end_fix' 줄을 추가한다. 이 파일은 core가 아직 받지 못해
이 PC에 보관한 기록(held.py: 시작일 미상·신규 화주)에 같은 방식을 적용한다.
- 보관 원본(rule_versions_held.jsonl)은 고치지도 지우지도 않는다. 수정은 별도 파일에 덧붙이기만 한다:
  DATA_DIR/rule_versions_held_fixes.jsonl (git 제외 data/ 안, PC 밖으로 나가지 않음).
- 한 줄 = {key(보관 기록 key), shipper_id, valid_to, created_at}. 날짜만, 실명·규칙 본문 없음.
- 보기 모양은 core with_fixes와 같다: valid_to = 가장 최근 수정 값, valid_to_original = 처음 값,
  valid_to_fixes = [{valid_to, created_at, local: True}](오래된 것 먼저). local = 이 PC에만(Supabase 연결 대기).
- 보관 기록을 Supabase로 올리는 core 변경(KHS) 때 이 수정 줄도 end_fix로 함께 올려야 한다(문서에 요청).
- 시작 시각(rules_since)·행·신고건·final_value는 읽지도 쓰지도 않는다.
"""

import json
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings

FILE = "rule_versions_held_fixes.jsonl"


def _path() -> Path:
    return get_settings().data_path / FILE


def read_all() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def for_record(shipper_id: str, key: str) -> list[dict]:
    """그 보관 기록의 수정 줄(오래된 것 먼저)."""
    return [x for x in read_all() if x.get("shipper_id") == shipper_id and x.get("key") == key]


def add(shipper_id: str, key: str, valid_to: str) -> dict:
    """수정 한 줄 덧붙이기(고치기·지우기 없음)."""
    item = {
        "key": key,
        "shipper_id": shipper_id,
        "valid_to": valid_to,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def with_fixes(shipper_id: str, record: dict) -> dict:
    """보관 기록(목록·상세)에 수정 줄을 붙인다. core rule_versions.with_fixes와 같은 모양 + local=True."""
    mine = for_record(shipper_id, str(record.get("key")))
    out = {
        **record,
        "valid_to_original": record.get("valid_to"),
        "valid_to_fixes": [
            {"valid_to": f.get("valid_to"), "created_at": f.get("created_at"), "local": True}
            for f in mine
        ],
    }
    if mine:
        out["valid_to"] = mine[-1].get("valid_to")
    return out
