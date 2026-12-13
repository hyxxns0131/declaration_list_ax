"""행 직접 추가·되돌리기: 화주 규칙이 미완성이면 행을 저장하기 전에 거절한다(12/09 신규 화주 검증, 승인 패치).

전에는 행을 먼저 저장한 뒤 신고 묶음 재계산에서 409가 나, 오류를 돌려주고도 행이 남았다.
가상 화주·가상 값만 쓴다.
"""

import pytest

from app.a1_history.rows import service
from app.a4_settings.engine.service import SettingsIncomplete
from app.a4_settings.shippers import service as shippers
from app.a4_settings.versions.tests.test_version_view import (  # noqa: F401  (fixture 재사용)
    rules,
    supa,
)
from app.core.schema.history import HistoryRow
from app.core.storage import work_db


def _new(rules_dir, code: str) -> str:  # noqa: F811
    return shippers.create_shipper(code, f"직접 추가 확인 {code[-2:]} (가상)", rules_dir)[
        "settings"
    ]["shipper_id"]


def test_manual_row_refused_before_save_when_rules_incomplete(rules, supa):  # noqa: F811
    sid = _new(rules, "TEST000000094")
    with pytest.raises(SettingsIncomplete):
        service.create_manual_row(sid, "BLTEST999", {"영문 제품명": "TEST"})
    assert work_db.list_rows(sid) == []


def test_restore_refused_before_save_when_rules_incomplete(rules, supa):  # noqa: F811
    sid = _new(rules, "TEST000000095")
    with pytest.raises(SettingsIncomplete):
        service.restore_row(HistoryRow(row_id="r95", shipper_id=sid, model="X"))
    assert work_db.list_rows(sid) == []


def test_manual_row_and_restore_work_when_rules_complete(rules, supa):  # noqa: F811
    """규칙을 모두 정한 화주(그리고 기본 화주 A)는 지금처럼 추가·되돌리기가 된다."""
    sid = _new(rules, "TEST000000096")
    cur = shippers.get_shipper(sid, rules)
    vals = {k: cur["default"].get(k) for k in cur["unset_keys"]}
    shippers.save_shipper_tracked(sid, {**cur["settings"], **vals}, rules, [])
    row = service.create_manual_row(sid, "BLTEST999", {"영문 제품명": "TEST"})
    assert [r.row_id for r in work_db.list_rows(sid)] == [row.row_id]
    a = service.create_manual_row("A", "BLTEST998", {"영문 제품명": "TEST A"})
    service.delete_row(a.row_id)
    service.restore_row(a)
    assert any(r.row_id == a.row_id for r in work_db.list_rows("A"))
