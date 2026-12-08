"""당시 규칙 조회 rules_at(shipper_id, since) (JUJ 12/04). 임시 DATA_DIR·rules만, Supabase는 core 함수를 가짜로 바꿔 읽기만.

확인: 지금 기간 → 지금 규칙 / 과거 기간 → 당시 규칙(PC 장부·보관 기록) / 못 찾으면 지금 규칙·기본값으로 대신하지 않음 /
Supabase 0건·조회 실패·날짜만 일치·여러 건을 구분.
"""

import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR, get_rules
from app.a4_settings.shippers import service as shippers
from app.a4_settings.shippers.tests.new_shipper import create_configured
from app.a4_settings.versions import held, ledger
from app.a4_settings.versions import rules_at as ra
from app.a4_settings.versions import service as versions
from app.core.config import get_settings
from app.core.storage import rule_versions


@pytest.fixture()
def rules(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon")
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    d = tmp_path / "rules"
    (d / "shippers").mkdir(parents=True)
    for name in ("catalog.json", "default.json", "customs_code.json"):
        shutil.copy(RULES_DIR / name, d / name)
    for name in ("A.json", "B.json"):
        shutil.copy(RULES_DIR / "shippers" / name, d / "shippers" / name)
    monkeypatch.setattr(versions, "_snapshot", lambda sid: {"history": {"columns": [], "rows": []}})

    def no_network(*_a, **_k):
        raise AssertionError("Supabase에 접속하면 안 됨(가짜로 바꾼 경우만)")

    monkeypatch.setattr(rule_versions.httpx, "post", no_network)
    monkeypatch.setattr(rule_versions.httpx, "get", no_network)
    yield d
    get_settings.cache_clear()


def _change(rules_dir, data: dict, sid: str = "A") -> str | None:
    """설정을 바꾸고(버전 기록 포함) 끝난 기간의 시작 시각을 돌려준다."""
    s = shippers.save_shipper_tracked(sid, data, rules_dir)
    versions.record_change(sid, s.before, s.after, s.previous_rules_since, None)
    return s.previous_rules_since


def _dump(settings) -> dict:
    return versions.rules_of(settings)


# --- 지금 기간 ---
def test_never_changed_initial_period_is_current(rules):
    r = engine.rules_at("A", None)
    assert r.ok and r.status == ra.CURRENT and r.source == "current"
    assert _dump(r.rules) == _dump(get_rules("A"))


def test_current_period_returns_current_rules(rules):
    _change(rules, {"max_rows_per_declaration": 2})
    now = engine.current_rules_since("A")
    r = engine.rules_at("A", now)
    assert r.status == ra.CURRENT and r.rules.max_rows_per_declaration == 2


# --- 과거 기간: PC 장부·보관 기록 ---
def test_past_periods_return_rules_of_that_period(rules):
    initial = _dump(get_rules("A"))
    _change(rules, {"max_rows_per_declaration": 2})
    second_start = engine.current_rules_since("A")
    _change(rules, {"max_rows_per_declaration": 3})

    first = engine.rules_at("A", None)  # 초기 기간(규칙 기록 전)
    assert first.ok and first.status == ra.PAST and first.source == "ledger"
    assert _dump(first.rules) == initial

    second = engine.rules_at("A", second_start)
    assert second.status == ra.PAST and second.rules.max_rows_per_declaration == 2
    assert (
        second.rules.shipper_id == "A" and second.rules.display_name == get_rules("A").display_name
    )
    assert engine.rules_at("A", engine.current_rules_since("A")).rules.max_rows_per_declaration == 3


def test_ledger_written_even_if_snapshot_fails(rules, monkeypatch):
    def boom(_sid):
        raise RuntimeError("snapshot")

    monkeypatch.setattr(versions, "_snapshot", boom)
    before = _dump(get_rules("A"))
    _change(rules, {"max_rows_per_declaration": 2})
    r = engine.rules_at("A", None)
    assert r.status == ra.PAST and _dump(r.rules) == before


def test_held_record_used_when_ledger_missing(rules):
    before = _dump(get_rules("A"))
    _change(rules, {"max_rows_per_declaration": 2})
    # 12/05 전에 PC에 보관된 시작일 미상 기록(지금은 core로 감)을 흉내 → 장부가 없을 때 이 기록을 쓴다
    held.add(
        "A",
        pseudonym="A사",
        reasons=[held.START_UNKNOWN],
        started_at=None,
        valid_to=None,
        changed=[],
        rules=before,
        snapshot={},
    )
    ledger._path().unlink()  # 장부가 생기기 전에 바꾼 PC를 흉내
    r = engine.rules_at("A", None)
    assert r.status == ra.PAST and r.source == "held" and _dump(r.rules) == before


def test_new_shipper_past_period(rules):
    sid = create_configured("TEST000000009", "Q")  # 12/08: 새 화주는 미설정 시작 → 모두 고른 뒤
    _change(rules, {"max_rows_per_declaration": 2}, sid)
    start = engine.current_rules_since(sid)
    _change(rules, {"max_rows_per_declaration": 3}, sid)
    r = engine.rules_at(sid, start)
    assert (
        r.status == ra.PAST and r.rules.max_rows_per_declaration == 2 and r.rules.shipper_id == sid
    )


# --- 못 찾으면 대신하지 않음 ---
def test_initial_period_not_found_is_not_substituted(rules):
    _change(rules, {"max_rows_per_declaration": 2})
    ledger._path().unlink()
    held._path().unlink(missing_ok=True)  # 12/05부터 기본 화주는 보관하지 않음
    r = engine.rules_at("A", None)
    assert not r.ok and r.status == ra.NOT_FOUND and r.rules is None


def test_new_shipper_unknown_period_not_found_without_supabase(rules, monkeypatch):
    sid = create_configured("TEST000000008", "R")
    _change(rules, {"max_rows_per_declaration": 2}, sid)
    called = []
    monkeypatch.setattr(rule_versions, "list_versions", lambda *a, **k: called.append(1) or [])
    r = engine.rules_at(sid, "2026-11-01T09:00:00+09:00", user_token="tok")
    assert (
        r.status == ra.NOT_FOUND and r.rules is None and not called
    )  # 신규 화주는 Supabase에 있을 수 없음


def test_incomplete_record_not_filled_with_defaults(rules):
    _change(rules, {"max_rows_per_declaration": 2})
    start = engine.current_rules_since("A")
    stored = _dump(get_rules("A"))
    stored.pop("color_check")  # 그 뒤 생긴 규칙 키를 흉내
    ledger.append("A", started_at="2026-11-01T09:00:00+09:00", ended_at=start, rules=stored)
    r = engine.rules_at("A", "2026-11-01T09:00:00+09:00")
    assert (
        r.status == ra.INCOMPLETE
        and r.rules is None
        and r.detail["missing_keys"] == ["color_check"]
    )


# --- Supabase(가짜, 읽기만): 0건·실패·날짜만·여러 건 구분 ---
PAST_TS = "2026-11-01T09:00:00+09:00"


def test_supabase_needs_token(rules):
    _change(rules, {"max_rows_per_declaration": 2})
    r = engine.rules_at("A", PAST_TS)  # 토큰 없음
    assert r.status == ra.UNAVAILABLE and r.rules is None


def test_supabase_empty_is_not_found_or_unreachable(rules, monkeypatch):
    _change(rules, {"max_rows_per_declaration": 2})
    monkeypatch.setattr(rule_versions, "list_versions", lambda *a, **k: [])
    r = engine.rules_at("A", PAST_TS, user_token="tok")
    assert r.status == ra.NOT_FOUND_OR_UNREACHABLE and r.rules is None
    assert "pending_count" in r.detail


def test_supabase_date_only_and_ambiguous(rules, monkeypatch):
    _change(rules, {"max_rows_per_declaration": 2})
    full_rules = _dump(get_rules("A"))
    one = [{"id": 11, "valid_from": "2026-11-01"}, {"id": 12, "valid_from": "2026-10-01"}]
    monkeypatch.setattr(rule_versions, "list_versions", lambda *a, **k: one)
    monkeypatch.setattr(
        rule_versions, "get_version", lambda vid, tok: {"id": vid, "rules": full_rules}
    )
    r = engine.rules_at("A", PAST_TS, user_token="tok")
    assert r.status == ra.DATE_ONLY and r.rules is None and r.detail["candidate_ids"] == [11]

    monkeypatch.setattr(
        rule_versions, "get_version", lambda vid, tok: None
    )  # 목록은 왔는데 하나 읽기 실패
    assert engine.rules_at("A", PAST_TS, user_token="tok").status == ra.NOT_FOUND_OR_UNREACHABLE

    two = [{"id": 11, "valid_from": "2026-11-01"}, {"id": 13, "valid_from": "2026-11-01"}]
    monkeypatch.setattr(rule_versions, "list_versions", lambda *a, **k: two)
    r = engine.rules_at("A", PAST_TS, user_token="tok")
    assert r.status == ra.AMBIGUOUS and r.rules is None and r.detail["candidate_ids"] == [11, 13]


def test_lookup_does_not_change_settings_or_records(rules):
    _change(rules, {"max_rows_per_declaration": 2})
    snap = (
        get_rules("A").model_dump(),
        ledger.read_all(),
        held.read_all(),
        engine.current_rules_since("A"),
    )
    for since in (None, engine.current_rules_since("A"), PAST_TS):
        engine.rules_at("A", since)
    assert snap == (
        get_rules("A").model_dump(),
        ledger.read_all(),
        held.read_all(),
        engine.current_rules_since("A"),
    )


def test_rules_since_unique_even_within_same_second(rules):
    _change(rules, {"max_rows_per_declaration": 2})
    a = engine.current_rules_since("A")
    _change(rules, {"max_rows_per_declaration": 3})
    b = engine.current_rules_since("A")
    assert a and b and a != b and b > a  # 기간 id가 겹치지 않음
