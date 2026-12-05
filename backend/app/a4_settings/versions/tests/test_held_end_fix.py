"""PC 보관 기록의 마지막 날 수정 줄(HS 결정 12/04와 같은 방식, JUJ).

가짜 Supabase(읽기만, 쓰기 호출은 실패)·임시 DATA_DIR만 쓴다. 실제 Supabase 접속·쓰기 없음.
확인: 보관 원본 그대로·수정 줄만 덧붙임 / 보기 모양 = core with_fixes와 같음 + local /
검사(비움·형식·시작일 이전·같은 날짜) / Supabase 버전 고치기는 core(KHS fix_valid_to)로만 /
rules_since·기존 행·설정 저장 값은 바뀌지 않음 / API.
"""

import json

import pytest

from app.a4_settings.shippers import overrides
from app.a4_settings.versions import held, held_fixes
from app.a4_settings.versions import service as versions
from app.a4_settings.versions.tests.test_version_view import (  # noqa: F401  (fixture 재사용)
    TOKEN,
    rules,
    supa,
)
from app.core.config import get_settings
from app.core.schema.history import HistoryRow
from app.core.storage import rule_versions, work_db


def _held(started_at: str | None = None, valid_to: str | None = "2026-12-10") -> dict:
    return held.add(
        "A",
        pseudonym="A사",
        reasons=[held.START_UNKNOWN] if started_at is None else [held.NEW_SHIPPER],
        started_at=started_at,
        valid_to=valid_to,
        changed=[],
        rules={},
        snapshot={},
    )


def test_fix_appends_line_and_keeps_held_original(rules, supa):  # noqa: F811
    h = _held()
    held_file = get_settings().data_path / held.FILE
    before = held_file.read_bytes()

    a = versions.fix_held_end("A", h["key"], "2026-12-12")
    b = versions.fix_held_end("A", h["key"], "2026-12-15")
    assert a == {"ok": True, "valid_to": "2026-12-12", "local": True}
    assert b["ok"] and b["valid_to"] == "2026-12-15" and b["local"] is True
    assert held_file.read_bytes() == before  # 보관 원본 그대로

    shown = versions.held_view("A", h["key"])["version"]
    assert shown["valid_to"] == "2026-12-15" and shown["valid_to_original"] == "2026-12-10"
    assert [f["valid_to"] for f in shown["valid_to_fixes"]] == ["2026-12-12", "2026-12-15"]
    assert all(f["local"] is True and f["created_at"] for f in shown["valid_to_fixes"])
    (listed,) = versions.list_view("A", TOKEN)["held"]
    assert listed["valid_to"] == "2026-12-15" and len(listed["valid_to_fixes"]) == 2
    assert rule_versions.pending_count() == 0  # Supabase 보관함도 그대로


def test_fix_lines_are_append_only_dates_only(rules, supa):  # noqa: F811
    h = _held()
    versions.fix_held_end("A", h["key"], "2026-12-12")
    path = get_settings().data_path / held_fixes.FILE
    first = path.read_text(encoding="utf-8")
    versions.fix_held_end("A", h["key"], "2026-12-15")
    assert path.read_text(encoding="utf-8").startswith(first)
    (x1, x2) = held_fixes.read_all()
    assert set(x2) == {"key", "shipper_id", "valid_to", "created_at"}


def test_empty_original_can_be_filled_later(rules, supa):  # noqa: F811
    h = _held(valid_to=None)
    out = versions.fix_held_end("A", h["key"], "2026-12-12")
    assert out["ok"]
    shown = versions.held_view("A", h["key"])["version"]
    assert shown["valid_to_original"] is None and shown["valid_to"] == "2026-12-12"


@pytest.mark.parametrize("bad", ["", "2026/12/12", "12-12"])
def test_invalid_date_not_recorded(rules, supa, bad):  # noqa: F811
    h = _held()
    out = versions.fix_held_end("A", h["key"], bad)
    assert out["ok"] is False and out["reason"]
    assert held_fixes.read_all() == []


def test_known_start_checked_unknown_start_format_only(rules, supa):  # noqa: F811
    known = _held(started_at="2026-12-01T09:00:00.000000+09:00")
    assert versions.fix_held_end("A", known["key"], "2026-11-30")["ok"] is False
    assert versions.fix_held_end("A", known["key"], "2026-12-01")["ok"] is True  # 시작일 당일 허용
    unknown = _held()
    assert versions.fix_held_end("A", unknown["key"], "2020-01-01")["ok"] is True


def test_same_date_and_missing_record_not_recorded(rules, supa):  # noqa: F811
    h = _held()
    out = versions.fix_held_end("A", h["key"], "2026-12-10")  # 원래 값과 같음
    assert out["ok"] and out.get("unchanged") is True
    assert versions.fix_held_end("A", "nope", "2026-12-12")["ok"] is False
    assert versions.fix_held_end("B", h["key"], "2026-12-12")["ok"] is False  # 다른 화주
    assert held_fixes.read_all() == []


def test_supabase_version_fix_goes_to_core_only(rules, supa, monkeypatch):  # noqa: F811
    calls = []

    def fake(shipper_id, version_id, valid_to, user_token, alias=None):
        calls.append((shipper_id, version_id, valid_to))
        return {"ok": True, "valid_to": valid_to}

    monkeypatch.setattr(rule_versions, "fix_valid_to", fake)
    assert versions.fix_end("A", 11, "2026-12-12", TOKEN)["ok"]
    assert calls == [("A", 11, "2026-12-12")]
    assert not (get_settings().data_path / held_fixes.FILE).exists()  # PC 수정 줄 없음


def test_fix_does_not_touch_rules_since_rows_or_settings(rules, supa):  # noqa: F811
    store = overrides.load()
    store["shippers"].setdefault("A", {})["rules_since"] = "2026-12-03T10:00:00.000000+09:00"
    overrides.save(store)
    settings_before = json.dumps(overrides.load(), sort_keys=True)
    r = HistoryRow(row_id="r1", shipper_id="A")
    r.set_ai("B/L Number", "BLX1")
    r.cells["B/L Number"].final_value = "BLX1-FIX"
    r.rule_since = "2026-11-25T09:00:00.000000+09:00"
    work_db.save_rows([r])
    row_before = work_db.get_row("r1").model_dump_json()

    versions.fix_held_end("A", _held()["key"], "2026-12-12")

    assert json.dumps(overrides.load(), sort_keys=True) == settings_before
    assert work_db.get_row("r1").model_dump_json() == row_before


def test_api_held_fix(rules, supa, monkeypatch):  # noqa: F811
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    c = TestClient(app)
    h = _held()
    base = "/api/settings/shippers/A/rule-versions/held"
    ok = c.post(f"{base}/{h['key']}/valid-to", json={"valid_to": "2026-12-12"})
    assert ok.status_code == 200 and ok.json() == {
        "ok": True,
        "valid_to": "2026-12-12",
        "local": True,
    }
    bad = c.post(f"{base}/{h['key']}/valid-to", json={"valid_to": "x"})
    assert bad.status_code == 200 and bad.json()["ok"] is False
    assert c.post(f"{base}/{h['key']}/valid-to", json={}).status_code == 422
    assert (
        c.post(
            "/api/settings/shippers/NOPE/rule-versions/held/k/valid-to",
            json={"valid_to": "2026-12-12"},
        ).status_code
        == 404
    )
    shown = c.get(f"{base}/{h['key']}").json()["version"]
    assert shown["valid_to"] == "2026-12-12" and shown["valid_to_fixes"][0]["local"] is True
    assert len(held_fixes.read_all()) == 1
