"""기업 설정 버전 기록(AGENTS 5-6, 규칙 버전 기준 확정 12/03) — 설정 저장 때 core rule_versions 부르기.
core가 아직 못 받는 기록(시작일 미상·신규 화주)은 건너뛰지 않고 PC에 보관(held.py)하는지도 본다.

실제 Supabase에 접속하지 않는다: core 모듈의 httpx.get·post를 가짜로 바꾸고, 가짜 주소가 아니면 바로 실패시킨다.
임시 rules 폴더·임시 DATA_DIR·임시 DB만 쓴다. 가상 화주(A사·B사)·가상 이름만.
"""

import json
import shutil
from datetime import datetime

import httpx
import pytest

from app.a4_settings.engine.service import RULES_DIR, get_rules
from app.a4_settings.shippers import overrides
from app.a4_settings.shippers import service as shippers
from app.a4_settings.versions import held
from app.a4_settings.versions import service as versions
from app.core.config import get_settings
from app.core.schema.history import HistoryRow
from app.core.storage import rule_versions, work_db

FAKE_URL = "https://example.supabase.co"
FAKE_REAL_NAME = "가상실명상사"  # 결과물에서 가려져야 하는 가상 이름(실제 화주명 아님)
TOKEN = "user-token"


@pytest.fixture()
def rules(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("SUPABASE_URL", FAKE_URL)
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
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    (data / "mask_names.json").write_text(
        json.dumps({"A": [FAKE_REAL_NAME]}, ensure_ascii=False), encoding="utf-8"
    )
    yield d
    get_settings.cache_clear()


def _resp(status: int, body: object = None) -> httpx.Response:
    return httpx.Response(
        status, json=body if body is not None else [], request=httpx.Request("GET", FAKE_URL)
    )


@pytest.fixture()
def supa(monkeypatch):
    """가짜 Supabase. last_no = 이미 쌓인 마지막 번호, post_status = 추가 응답 코드 순서."""
    state: dict = {"last_no": 0, "post_status": [], "posted": [], "calls": 0}

    def get(url, params=None, headers=None, timeout=None):
        assert url.startswith(FAKE_URL), "실제 Supabase 주소로 나가면 안 됨"
        state["calls"] += 1
        return _resp(200, [{"version_no": state["last_no"]}] if state["last_no"] else [])

    def post(url, json=None, headers=None, timeout=None):
        assert url.startswith(FAKE_URL), "실제 Supabase 주소로 나가면 안 됨"
        assert headers["Authorization"] == f"Bearer {TOKEN}"
        state["calls"] += 1
        st = state["post_status"].pop(0) if state["post_status"] else 201
        if st < 300:
            state["posted"].append(json)
            state["last_no"] = json["version_no"]
        return _resp(st, [] if st < 300 else {"message": "x"})

    monkeypatch.setattr(rule_versions.httpx, "get", get)
    monkeypatch.setattr(rule_versions.httpx, "post", post)
    return state


def _row(rid: str, final_bl: str | None = None) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A")
    r.set_ai("B/L Number", "BLTEST001")
    r.set_ai("제조사", f"{FAKE_REAL_NAME} (TESTCODE1)")
    if final_bl:
        r.cells["B/L Number"].final_value = final_bl
    r.confirmed = True  # 버전 기록엔 확인함 행만 들어간다(HS 결정 12/04 (가))
    return r


def _flip(rules_dir, key="color_check", sid="A") -> dict:
    return {key: not get_rules(sid, rules_dir).model_dump()[key]}


def _save(rules_dir, data, sid="A", token: str | None = TOKEN, valid_to: str | None = None) -> dict:
    """라우터 PUT과 같은 순서: 설정 저장 → 버전 기록(재계산 전)."""
    s = shippers.save_shipper_tracked(sid, data, rules_dir)
    return versions.record_change(sid, s.before, s.after, s.previous_rules_since, token, valid_to)


def _prime(rules_dir, sid="A") -> str:
    """버전 기록 전부터 쓰던 규칙을 한 번 바꿔 새 규칙의 적용 시각(rules_since)을 만들어 둔다.
    12/05부터 기본 화주의 시작일 미상 기록은 core로 가므로, 가짜 표 상태를 건드리지 않게 설정 저장만 한다."""
    shippers.save_shipper_tracked(sid, _flip(rules_dir, "merge_spare_parts", sid), rules_dir)
    return overrides.entry(sid)["rules_since"]


# --- 순수 함수 ---
def test_changed_list_and_rules_of(rules):
    assert versions.changed_list({"a": 1, "b": 2, "c": 3}, {"a": 1, "b": 5, "d": 4}) == [
        {"key": "b", "before": 2, "after": 5},
        {"key": "c", "before": 3, "after": None},
        {"key": "d", "before": None, "after": 4},
    ]
    assert versions.changed_list({"a": [1]}, {"a": [1]}) == []
    r = versions.rules_of(get_rules("A", rules))
    assert not {"mask_names", "display_name", "shipper_id"} & set(r)  # 실명·이름·내부 id 없음
    assert "color_check" in r


# --- 저장: 규칙 전체 + 바뀐 설정 + 재계산 전 결과물 ---
def test_change_records_full_rules_changed_and_snapshot(rules, supa):
    since = _prime(rules)
    work_db.save_rows([_row("r1", final_bl="BLTEST001-FIX")])
    old_rules = versions.rules_of(get_rules("A", rules))
    change = _flip(rules)
    rec = _save(rules, change)

    assert rec["status"] == versions.SAVED and rec["version_no"] == 1
    assert rec["changed_keys"] == ["color_check"]
    assert get_rules("A", rules).model_dump()["color_check"] == change["color_check"]  # 설정 적용
    (sent,) = supa["posted"]
    assert sent["shipper"] == "A사"
    assert sent["rules"] == old_rules  # 끝난 기간의 규칙 '전체'
    assert sent["changed"] == [
        {"key": "color_check", "before": not change["color_check"], "after": change["color_check"]}
    ]
    assert (
        sent["valid_from"] == since[:10] and sent["valid_to"] is None
    )  # 전 규칙을 저장한 날(표는 date)
    assert sent["name"] == rule_versions.default_name("A", since[:10], None)
    flat = json.dumps(sent["snapshot"], ensure_ascii=False)
    assert "BLTEST001-FIX" in flat and FAKE_REAL_NAME not in flat  # 확정 값, 화주명 가림
    assert not (get_settings().data_path / "rule_versions").exists()  # 로컬 버전 저장소 없음


def test_rules_since_is_timezone_aware_and_moves_only_on_change(rules, supa):
    since = _prime(rules)
    assert datetime.fromisoformat(since).tzinfo is not None
    assert _save(rules, {})["status"] == versions.UNCHANGED
    assert overrides.entry("A")["rules_since"] == since  # 같은 설정 저장은 시작 시각을 바꾸지 않음
    _save(rules, _flip(rules))
    assert supa["posted"][0]["valid_from"] == since[:10]  # 끝난 기간 = 첫 변경 때부터
    new_since = overrides.entry("A")["rules_since"]
    assert datetime.fromisoformat(new_since) >= datetime.fromisoformat(since)  # 새 규칙 적용 시각


def test_same_settings_resave_records_nothing(rules, supa, monkeypatch):
    _prime(rules)
    calls = []
    monkeypatch.setattr(versions, "_snapshot", lambda sid: calls.append(sid) or {})
    cur = get_rules("A", rules).model_dump()
    assert _save(rules, {"color_check": cur["color_check"]})["status"] == versions.UNCHANGED
    assert _save(rules, {})["status"] == versions.UNCHANGED
    assert calls == [] and supa["calls"] == 0


def test_final_value_untouched(rules, supa):
    _prime(rules)
    work_db.save_rows([_row("r1", final_bl="BLTEST001-FIX")])
    _save(rules, _flip(rules))
    assert work_db.get_row("r1").cells["B/L Number"].final_value == "BLTEST001-FIX"


# --- 실패해도 설정 저장은 그대로(5-6) ---
def test_offline_queues_and_settings_saved(rules, supa):
    _prime(rules)
    change = _flip(rules)
    rec = _save(rules, change, token=None)  # Supabase 로그인 정보 없음 → PC에 보관
    assert rec["status"] == versions.QUEUED and "이미 저장·적용" in rec["message"]
    assert rule_versions.pending_count() == 1 and supa["calls"] == 0
    assert get_rules("A", rules).model_dump()["color_check"] == change["color_check"]
    # 다음 저장 때 보관분부터 순서대로 올라간다(core flush)
    rec2 = _save(rules, {"max_rows_per_declaration": 7})
    assert rec2["status"] == versions.SAVED
    assert [p["changed"][0]["key"] for p in supa["posted"]] == [
        "color_check",
        "max_rows_per_declaration",
    ]
    assert rule_versions.pending_count() == 0


def test_queued_when_supabase_errors(rules, supa):
    _prime(rules)
    supa["post_status"] = [503]
    change = _flip(rules)
    rec = _save(rules, change)
    assert rec["status"] == versions.QUEUED
    assert rule_versions.pending_count() == 1  # 임시 DATA_DIR에만 보관
    assert get_rules("A", rules).model_dump()["color_check"] == change["color_check"]


def test_failed_when_rejected(rules, supa):
    _prime(rules)
    supa["post_status"] = [400]
    change = _flip(rules)
    rec = _save(rules, change)
    assert rec["status"] == versions.FAILED and rule_versions.pending_count() == 0
    assert get_rules("A", rules).model_dump()["color_check"] == change["color_check"]


def test_snapshot_failure_keeps_settings(rules, supa, monkeypatch):
    _prime(rules)

    def boom(_sid):
        raise RuntimeError("db")

    monkeypatch.setattr(versions, "_snapshot", boom)
    change = _flip(rules)
    rec = _save(rules, change)
    # 12/09: 조회 오류여도 규칙 기록은 남기고 결과물은 비운 채 '조회 실패'로 표시(완료처럼 보이지 않게 안내)
    assert rec["status"] == versions.SAVED and rec["result_missing"] == versions.SNAPSHOT_ERROR
    assert "결과물은 기록하지 못함" in rec["message"]
    posted = supa["posted"][-1]
    assert posted["snapshot"]["empty_reason"] == versions.SNAPSHOT_ERROR
    assert posted["snapshot"]["history"] is None and posted["changed"][0]["key"] == "color_check"
    assert get_rules("A", rules).model_dump()["color_check"] == change["color_check"]


# --- 종료 날짜(담당자 입력) ---
def test_valid_to_sent_with_record(rules, supa):
    since = _prime(rules)
    rec = _save(rules, _flip(rules), valid_to="2099-12-31")
    assert rec["status"] == versions.SAVED
    (sent,) = supa["posted"]
    assert sent["valid_from"] == since[:10] and sent["valid_to"] == "2099-12-31"
    assert sent["name"] == rule_versions.default_name("A", since[:10], "2099-12-31")


def test_check_valid_to():
    since = "2026-11-20T09:15:30+09:00"
    assert versions.check_valid_to(None, since) is None
    assert versions.check_valid_to("2026-11-20", since) is None  # 같은 날 가능(표 check와 같음)
    assert "형식" in versions.check_valid_to("2026/11/30", since)
    assert "앞입니다" in versions.check_valid_to("2026-11-19", since)
    assert versions.check_valid_to("2020-01-01", None) is None  # 시작일 미상이면 순서 검사 없음


# --- 시작일 미상: 기본 화주는 core로(12/05, start_unknown), 새 화주만 PC에 보관 ---
def test_first_version_start_unknown_goes_to_core(rules, supa):
    work_db.save_rows([_row("r1", final_bl="BLTEST001-FIX")])
    old_rules = versions.rules_of(get_rules("A", rules))
    change = _flip(rules)
    rec = _save(rules, change, valid_to="2026-12-02")  # 버전 기록 전부터 쓰던 규칙 → 시작일 미상
    assert rec["status"] == versions.SAVED and rec["version_no"] == 1
    assert held.for_shipper("A") == [] and rule_versions.pending_count() == 0  # PC 보관 없음
    (p,) = supa["posted"]
    assert (
        p["start_unknown"] is True and p["valid_from"] is None and p["started_at"] is None
    )  # 임의 날짜 없음
    assert p["valid_to"] == "2026-12-02" and p["rules"] == old_rules
    flat = json.dumps(p["snapshot"], ensure_ascii=False)
    assert "BLTEST001-FIX" in flat and FAKE_REAL_NAME not in flat  # 마지막 결과물, 화주명 가림
    assert rec["label"] == "A사_규칙_v1_시작일미상-20261202"
    assert get_rules("A", rules).model_dump()["color_check"] == change["color_check"]  # 저장은 됨
    since = overrides.entry("A")["rules_since"]
    assert datetime.fromisoformat(since).tzinfo is not None
    second = _save(rules, _flip(rules))
    assert second["status"] == versions.SAVED and second["version_no"] == 2
    assert (
        supa["posted"][1]["valid_from"] == since[:10]
        and supa["posted"][1]["start_unknown"] is False
    )


def test_new_shipper_is_held_with_internal_id_and_no_name(rules, supa):
    # 12/08: 새 화주는 미설정 시작. 처음 고른 저장도 규칙 변경이라 보관된다(신규 화주)
    # 12/09: 첫 기간의 시작 = 등록 시각 → '시작일 미상'이 아니다
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    created = overrides.entry(sid)["rules_since"]
    first = _save(
        rules, {k: shippers.default(rules).get(k) for k in shippers.unset_keys(sid)}, sid=sid
    )
    assert first["status"] == versions.HELD
    rec = _save(rules, _flip(rules, "merge_spare_parts", sid=sid), sid=sid)
    assert rec["status"] == versions.HELD and "새로 추가한 화주" in rec["message"]
    assert supa["calls"] == 0 and rule_versions.pending_count() == 0
    newest, oldest = held.for_shipper(sid)
    assert oldest["reasons"] == [held.NEW_SHIPPER] and oldest["started_at"] == created
    assert newest["reasons"] == [held.NEW_SHIPPER] and newest["shipper_id"] == sid != "C"
    assert newest["pseudonym"] == "C사"  # 내부 id와 표시 가명을 따로
    # 시작 시각은 시·분·초·시간대까지 그대로
    started = datetime.fromisoformat(newest["started_at"])
    assert started.tzinfo is not None and newest["started_at"] == oldest_since(sid, rules)
    whole = json.dumps(held.read_all(), ensure_ascii=False)
    assert "TEST000000003" not in whole  # 통관고유부호 없음
    assert "display_name" not in newest["rules"] and "shipper_id" not in newest["rules"]


def oldest_since(sid, rules_dir) -> str:
    """보관 기록 두 개 중 최신 것의 started_at = 첫 변경 때 남긴 rules_since(이후 바뀐 값이 아님)."""
    newest = held.for_shipper(sid)[0]
    assert overrides.entry(sid)["rules_since"] >= newest["started_at"]
    return newest["started_at"]


# --- API(PUT): 버전 결과 안내 + 재계산 + 확정 값 유지 ---
def test_api_put_reports_rule_version_and_keeps_final_value(rules, supa, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    _prime(rules)  # 패치 전에(테스트 도우미는 rules 폴더를 직접 넘김)
    real = shippers.save_shipper_tracked
    monkeypatch.setattr(  # API는 기본 rules 폴더를 쓴다 → 임시 rules 폴더로(실제 저장소 파일 보호)
        shippers, "save_shipper_tracked", lambda sid, data: real(sid, data, rules)
    )
    work_db.save_rows([_row("r1", final_bl="BLTEST001-FIX")])
    r = TestClient(app).put("/api/settings/shippers/A", json={"settings": _flip(rules)})
    assert r.status_code == 200, r.text
    body = r.json()
    # 테스트에선 로그인을 끄므로 Supabase 토큰이 없다 → PC에 보관(설정은 저장됨)
    assert body["rule_version"]["status"] == versions.QUEUED
    assert body["applies_to"] == "new_rows" and "rebuilt" not in body  # 기존 행 재계산 안 함(12/03)
    assert work_db.get_row("r1").cells["B/L Number"].final_value == "BLTEST001-FIX"
    assert supa["calls"] == 0


def test_api_put_ignores_client_valid_to_and_records_auto_date(rules, supa, monkeypatch):
    """회의 결정 12/05: 종료일은 담당자가 적지 않는다. 예전 화면이 엉뚱한 valid_to를 보내도 막지 않고 무시하고,
    이전 버전 종료일 = 새 규칙 시작 시각(저장 성공 시각)의 날짜로 자동 기록(예전 동작: 2000-01-01이면 422)."""
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    since = _prime(rules)
    real = shippers.save_shipper_tracked
    monkeypatch.setattr(shippers, "save_shipper_tracked", lambda sid, data: real(sid, data, rules))
    seen = []
    real_record = versions.record_change

    def spy(sid, before, after, prev_since, token, valid_to=None, **unset):  # 미설정 목록(12/09)
        seen.append((prev_since, valid_to))
        return real_record(sid, before, after, prev_since, token, valid_to, **unset)

    monkeypatch.setattr(versions, "record_change", spy)
    change = _flip(rules)
    r = TestClient(app).put(
        "/api/settings/shippers/A", json={"settings": change, "valid_to": "2000-01-01"}
    )
    assert r.status_code == 200
    assert get_rules("A", rules).model_dump()["color_check"] == change["color_check"]
    new_since = overrides.entry("A")["rules_since"]
    assert new_since > since
    assert seen == [
        (since, new_since[:10])
    ]  # 이전 기간 시작 = 예전 시작 시각, 종료일 = 새 시작 시각의 날짜
