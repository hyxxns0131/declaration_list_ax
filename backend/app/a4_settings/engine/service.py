"""화주 설정 → A1·A3에 주입: get_rules(shipper_id). 담당: JUJ [신규] A4-2

3단으로 합친다(팀 협의 11/30: 저장소 파일은 기본값으로 읽기만, 화면 저장 값은 DATA_DIR):
  rules/default.json(공통 기본값) → rules/shippers/<id>.json(기본 화주 A·B) → DATA_DIR/shipper_settings.json(화면 저장 값)
등록 안 된 화주는 공통 기본값으로 시작한다(RULES 11-9 '새 화주 기본값').
코드에 화주 이름을 쓰지 않는다(AGENTS 원칙 2).
"""

import json
import re
from pathlib import Path

from app.a4_settings.shippers import overrides
from app.core.config import REPO_ROOT
from app.core.schema.shipper import ShipperSettings

RULES_DIR = REPO_ROOT / "backend" / "rules"

# 화면 저장 값(values)으로 덮어쓰지 않는 키: id·이름은 저장소/등록 정보, group_by_maker는 끌 수 없음(RULES 11-6),
# mask_names는 DATA_DIR/mask_names.json만 쓴다(core/masking.py)
NOT_OVERRIDABLE = frozenset({"shipper_id", "display_name", "group_by_maker", "mask_names"})


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _safe(shipper_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", shipper_id)


def base_layer(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """저장소 화주 파일 + (화면에서 추가한 화주면) id·이름. 화면 저장 값은 뺀다.
    save_shipper가 '기본과 다른 키'만 저장할 때 기준으로 쓴다(기본 = default.json + 이 값)."""
    safe = _safe(shipper_id)
    if not safe:
        return {}
    layer = _load(rules_dir / "shippers" / f"{safe}.json")
    e = overrides.entry(safe)
    if e and e.get("created"):
        layer = {"shipper_id": safe, "display_name": e.get("display_name", safe), **layer}
    return layer


def saved_values(shipper_id: str) -> dict:
    """화면에서 저장한 값(덮어쓸 수 없는 키는 뺀다)."""
    safe = _safe(shipper_id)
    e = overrides.entry(safe) if safe else None
    values = (e or {}).get("values") or {}
    return {k: v for k, v in values.items() if k not in NOT_OVERRIDABLE}


def merge_rules(default: dict, shipper: dict, shipper_id: str) -> ShipperSettings:
    """순수 함수: 기본값 + 화주 값 → ShipperSettings. group_by_maker는 끌 수 없다(RULES 11-6)."""
    data = {**default, **shipper}
    data["shipper_id"] = shipper.get("shipper_id", shipper_id)
    data["display_name"] = shipper.get("display_name", shipper_id)
    data["group_by_maker"] = True
    return ShipperSettings.model_validate(data)


def get_rules(shipper_id: str, rules_dir: Path = RULES_DIR) -> ShipperSettings:
    """A0·A1·A2·A3가 부르는 공개 함수. 모양(인자·반환)은 바꾸지 않는다."""
    default = _load(rules_dir / "default.json")
    shipper = {**base_layer(shipper_id, rules_dir), **saved_values(shipper_id)}
    return merge_rules(default, shipper, shipper_id)


def rule(settings: ShipperSettings, key: str, fallback: object = None) -> object:
    """스위치 값 읽기(ShipperSettings에 선언 안 된 키도 extra로 들어 있다)."""
    return getattr(settings, key, fallback)
