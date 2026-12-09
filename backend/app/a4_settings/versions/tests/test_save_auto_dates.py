"""저장 확정 시 버전 날짜 자동 기록(회의 결정 12/05). 담당: JUJ

가상 화주·임시 rules 폴더·임시 DATA_DIR만 쓴다. Supabase는 test_version_view의 가짜(읽기만, 쓰기 호출 시 실패)를,
버전 기록은 record_change를 바꿔 끼워 받은 값만 확인한다(실제 쓰기 없음).
- 규칙이 바뀐 저장 → 새 시작 시각(rules_since) = 저장 성공 시각, 끝난 버전 종료일 = 그 날짜
- 변경 없는 저장 → 새 시작 시각 없음, 버전 기록 'unchanged'
- 화면이 보낸 종료일은 쓰지 않음(수동 입력 없음)
- 기존 행(final_value·rule_since)은 그대로
"""

from datetime import datetime

from fastapi.testclient import TestClient

from app.a4_settings import router as settings_router
from app.a4_settings.engine.service import get_rules
from app.a4_settings.shippers import overrides
from app.a4_settings.shippers import service as shippers
from app.a4_settings.versions import service as versions
from app.a4_settings.versions.tests.test_version_view import (  # noqa: F401  (fixture 재사용)
    rules,
    supa,
)
from app.core.config import get_settings
from app.core.schema.history import HistoryRow
from app.core.storage import work_db


def _client(monkeypatch, rules_dir, seen: list) -> TestClient:
    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    real = shippers.save_shipper_tracked
    monkeypatch.setattr(
        shippers, "save_shipper_tracked", lambda sid, data: real(sid, data, rules_dir)
    )

    def fake_record(
        sid, before, after, prev_since, token, valid_to=None, **unset
    ):  # 미설정 목록(12/09)
        changed = versions.changed_list(versions.rules_of(before), versions.rules_of(after))
        seen.append(
            {"prev_since": prev_since, "valid_to": valid_to, "changed": [c["key"] for c in changed]}
        )
        return {"status": "saved" if changed else "unchanged", "message": ""}

    monkeypatch.setattr(versions, "record_change", fake_record)
    return TestClient(app)


def _flip(rules_dir, key="color_check") -> dict:
    return {key: not get_rules("A", rules_dir).model_dump()[key]}


def test_changed_save_records_start_and_previous_end_at_same_moment(rules, supa, monkeypatch):  # noqa: F811
    seen: list = []
    c = _client(monkeypatch, rules, seen)
    before_save = datetime.now().astimezone()
    assert c.put("/api/settings/shippers/A", json={"settings": _flip(rules)}).status_code == 200
    first = overrides.entry("A")["rules_since"]
    assert datetime.fromisoformat(first) >= before_save.replace(microsecond=0)
    assert seen[-1] == {"prev_since": None, "valid_to": first[:10], "changed": ["color_check"]}

    assert c.put("/api/settings/shippers/A", json={"settings": _flip(rules)}).status_code == 200
    second = overrides.entry("A")["rules_since"]
    assert second > first
    # 끝난 버전 = [first 시작 ~ second 날짜], 새 버전은 second부터
    assert seen[-1] == {"prev_since": first, "valid_to": second[:10], "changed": ["color_check"]}


def test_unchanged_save_makes_no_new_version_or_start(rules, supa, monkeypatch):  # noqa: F811
    seen: list = []
    c = _client(monkeypatch, rules, seen)
    c.put("/api/settings/shippers/A", json={"settings": _flip(rules)})
    since = overrides.entry("A")["rules_since"]
    same = {"color_check": get_rules("A", rules).model_dump()["color_check"]}
    r = c.put("/api/settings/shippers/A", json={"settings": same})
    assert r.status_code == 200 and r.json()["rule_version"]["status"] == "unchanged"
    assert overrides.entry("A")["rules_since"] == since  # 새 시작 시각 없음
    assert seen[-1]["changed"] == []


def test_client_valid_to_is_ignored(rules, supa, monkeypatch):  # noqa: F811
    seen: list = []
    c = _client(monkeypatch, rules, seen)
    r = c.put("/api/settings/shippers/A", json={"settings": _flip(rules), "valid_to": "1999-01-01"})
    assert r.status_code == 200
    assert seen[-1]["valid_to"] == overrides.entry("A")["rules_since"][:10] != "1999-01-01"


def test_auto_valid_to_without_new_start_is_today(rules):  # noqa: F811
    assert settings_router.auto_valid_to("A", None) == datetime.now().date().isoformat()


def test_save_keeps_existing_rows_and_final_value(rules, supa, monkeypatch):  # noqa: F811
    r = HistoryRow(row_id="r1", shipper_id="A")
    r.set_ai("B/L Number", "BLX1")
    r.cells["B/L Number"].final_value = "BLX1-FIX"
    r.rule_since = "2026-11-25T09:00:00.000000+09:00"
    work_db.save_rows([r])
    before = work_db.get_row("r1").model_dump_json()
    c = _client(monkeypatch, rules, [])
    assert c.put("/api/settings/shippers/A", json={"settings": _flip(rules)}).status_code == 200
    assert work_db.get_row("r1").model_dump_json() == before
