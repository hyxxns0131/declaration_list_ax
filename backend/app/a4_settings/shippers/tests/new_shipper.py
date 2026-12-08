"""테스트 도우미: 새로 등록한 화주는 모든 업무 규칙이 '미설정'으로 시작한다(12/08).
설정을 다 고른 새 화주가 필요한 테스트는 configure()로 미설정 키마다 값을 직접 정해 저장한다
(사용자가 화면에서 하나씩 고른 것과 같음). 담당: JUJ"""

from pathlib import Path

from app.a4_settings.engine.service import RULES_DIR, unset_keys
from app.a4_settings.shippers import service


def configure(shipper_id: str, rules_dir: Path = RULES_DIR, **values: object) -> str:
    """미설정 키를 모두 정한다: values에 준 값, 나머지는 공통 기본값을 '직접 고른 값'으로."""
    base = service.default(rules_dir)
    data = {k: values.get(k, base.get(k)) for k in unset_keys(shipper_id)}
    service.save_shipper(shipper_id, data, rules_dir)
    assert unset_keys(shipper_id) == []
    return shipper_id


def create_configured(code: str, name: str, rules_dir: Path = RULES_DIR) -> str:
    sid = service.create_shipper(code, name, rules_dir)["settings"]["shipper_id"]
    return configure(sid, rules_dir)
