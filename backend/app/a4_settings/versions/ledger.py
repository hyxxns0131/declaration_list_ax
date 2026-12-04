"""규칙 기간 장부 — 끝난 규칙 기간의 실제 적용 규칙을 시작 시각 그대로 이 PC에 남긴다. 담당: JUJ (rules_at, 12/04)

왜: rules_at(shipper_id, since)가 과거 기간의 당시 규칙을 정확히 찾아야 한다.
- Supabase `rule_versions`·core 보관함은 시작일이 날짜(date)뿐이라 같은 날 두 번 바꾸면 기간을 가를 수 없다.
- 행의 rule_since(KHS)와 이 PC의 rules_since(설정 항목)는 같은 시각 문자열이므로, 여기 기록으로 정확히 맞춘다.

파일: DATA_DIR/rule_periods.jsonl (git 제외 data/ 안, PC 밖으로 나가지 않음, 추가만).
- 한 줄 = {shipper_id(내부 id), started_at(그 기간 시작 시각, 초기 기간이면 None), ended_at, rules, recorded_at}
- rules = 그 기간의 실제 적용 규칙(versions.service.rules_of — 화주 이름·실명 목록·id는 뺌). 값을 바꾸지 않으려고 가리지 않는다
  (화주 설정 파일 shipper_settings.json과 같은 PC 안 규칙 값이다).
Supabase로 보내지 않는다. 버전 기록(Supabase·보관)과는 따로, 규칙이 바뀐 저장마다 한 번 남긴다(결과물 묶음 실패와 무관).
"""

import json
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings

FILE = "rule_periods.jsonl"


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


def append(shipper_id: str, *, started_at: str | None, ended_at: str | None, rules: dict) -> dict:
    """한 줄 추가(덧붙이기만). 돌려주는 값 = 저장한 줄."""
    item = {
        "shipper_id": shipper_id,
        "started_at": started_at,
        "ended_at": ended_at,
        "rules": rules,
        "recorded_at": datetime.now().astimezone().isoformat(timespec="seconds"),
    }
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def find(shipper_id: str, started_at: str | None) -> dict | None:
    """그 화주·그 시작 시각(초기 기간이면 None)의 기록. 여러 줄이면 마지막 것."""
    hits = [
        x
        for x in read_all()
        if x.get("shipper_id") == shipper_id and x.get("started_at") == started_at
    ]
    return hits[-1] if hits else None
