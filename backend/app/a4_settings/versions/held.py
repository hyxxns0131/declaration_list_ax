"""core가 아직 받지 못하는 규칙 버전 기록을 이 PC에 보관한다(건너뛰지 않음). 담당: JUJ (규칙 버전 기준 확정 12/03)

보관하는 경우(12/05부터):
- 신규 화주만: core pseudonym()·표 check가 A~Z 한 글자만 받는다(새 화주의 시작일 미상도 함께 표시).
- 기본 화주(A·B)의 시작일 미상은 더 이상 보관하지 않는다 — core·표가 start_unknown을 받는다
  (마이그레이션 20261204000000_rule_versions_v2). 예전에 보관한 시작일 미상 기록은 지우지도, 자동으로 올리지도 않고
  읽기 전용으로 보인다(이름은 보관 key로 고정, naming.held_label). 여기 기록은 읽기·추가만 한다.

파일: DATA_DIR/rule_versions_held.jsonl (git 제외 data/ 안, PC 밖으로 나가지 않음).
- 한 줄 = core save_version과 같은 내용 + started_at(시각·시간대 그대로, 미상이면 None)
  + 내부 화주 id(S0003 등)와 표시 가명(C사 등)을 따로.
- 실명은 넣지 않는다: 규칙에서 화주 이름·실명 목록을 빼고(service.rules_of), 화주명·연락처를 core mask_screen으로 가린다.
"""

import json
import uuid
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings

FILE = "rule_versions_held.jsonl"

START_UNKNOWN = "start_unknown"
NEW_SHIPPER = "new_shipper"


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


def add(
    shipper_id: str,
    *,
    pseudonym: str | None,
    reasons: list[str],
    started_at: str | None,
    valid_to: str | None,
    changed: list[dict],
    rules: dict,
    snapshot: dict,
) -> dict:
    """한 줄 추가(덧붙이기만). 돌려주는 값 = 저장한 기록."""
    from app.core.masking import mask_screen  # 늦게 불러 순환 import를 피한다

    item = mask_screen(
        {
            "key": uuid.uuid4().hex[:12],
            "shipper_id": shipper_id,  # 내부 id(S0003 등). Supabase에는 올리지 않는다
            "pseudonym": pseudonym,  # 표시 가명(C사 등, 화주 약칭에서). 통관고유부호·실명은 넣지 않는다
            "reasons": reasons,
            "started_at": started_at,
            "start_unknown": started_at is None,
            "valid_to": valid_to,
            "changed": changed,
            "rules": rules,
            "snapshot": snapshot,
            "held_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
    )
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
    return item


def for_shipper(shipper_id: str) -> list[dict]:
    """그 화주의 보관 기록(최신 먼저)."""
    return [x for x in reversed(read_all()) if x.get("shipper_id") == shipper_id]


def get(shipper_id: str, key: str) -> dict | None:
    return next((x for x in for_shipper(shipper_id) if x.get("key") == key), None)
