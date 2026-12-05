"""규칙 버전 보기(⑤, 읽기 전용). 가상 버전 데이터만, 실제 Supabase 접속·쓰기 없음(core httpx를 가짜로).

확인: 목록·과거 버전·현재 보기 / 다른 화주 기록 숨김 / 빈 목록은 '기록 없음'으로 단정하지 않음 /
로그인·설정 없음 / 신규 화주 / 보기는 설정·행·보관함을 바꾸지 않음(쓰기 호출 없음).
"""

import json
import shutil

import httpx
import pytest

from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import overrides
from app.a4_settings.versions import service as versions
from app.core.config import get_settings
from app.core.schema.history import HistoryRow
from app.core.storage import rule_versions, work_db

FAKE_URL = "https://example.supabase.co"
TOKEN = "user-token"

HIST_COLS = [f"칸{i}" for i in range(1, 27)]
ITEM_COLS = [f"항목{i}" for i in range(1, 16)]
SNAP = {
    "snapshot_version": 1,
    "shipper": "A사",
    "at": "2026-11-30 10:00",
    "counts": {"rows": 2, "declarations": 1},
    "history": {"columns": HIST_COLS, "rows": [["BLV1"] + [""] * 25, [], ["BLV2"] + [""] * 25]},
    "item_sheet": {
        "columns": ITEM_COLS,
        "declarations": [
            {"no": 1, "declaration_id": "D1", "record_nos": ["R1"], "rows": [["x"] * 15]}
        ],
    },
}
ROW = {
    "id": 11,
    "shipper": "A사",
    "version_no": 2,
    "name": "A사 규칙 2026-11-25 ~",
    "valid_from": "2026-11-25",
    "valid_to": None,
    "changed": [{"key": "color_check", "before": False, "after": True}],
    "rules": {"shipper_id": "A", "color_check": False},
    "snapshot": SNAP,
    "created_at": "2026-12-01T01:00:00+00:00",
}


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
    yield d
    get_settings.cache_clear()


@pytest.fixture()
def supa(monkeypatch):
    """가짜 Supabase(읽기만). rows = 표에 있는 기록, fail = 연결 실패 흉내. post는 부르면 실패."""
    state: dict = {"rows": [ROW], "fail": False, "gets": []}

    def get(url, params=None, headers=None, timeout=None):
        assert url.startswith(FAKE_URL), "실제 Supabase 주소로 나가면 안 됨"
        state["gets"].append(dict(params or {}))
        if state["fail"]:
            raise httpx.ConnectError("offline")
        rows = state["rows"]
        if (params or {}).get(
            "kind"
        ) == "eq.end_fix":  # 마지막 날 수정 줄(12/04) — 이 가짜 표에는 없음
            return httpx.Response(200, json=[], request=httpx.Request("GET", url))
        if "id" in (params or {}):
            vid = int(params["id"].split(".")[1])
            return httpx.Response(
                200, json=[r for r in rows if r["id"] == vid], request=httpx.Request("GET", url)
            )
        shipper = params["shipper"].split(".", 1)[1]
        body = [
            {k: r.get(k) for k in rule_versions.LIST_FIELDS.split(",")}
            for r in rows
            if r["shipper"] == shipper
        ]
        return httpx.Response(200, json=body, request=httpx.Request("GET", url))

    def post(*_a, **_k):
        raise AssertionError("버전 보기는 Supabase에 쓰면 안 됨")

    monkeypatch.setattr(rule_versions.httpx, "get", get)
    monkeypatch.setattr(rule_versions.httpx, "post", post)
    return state


def test_list_view_ok(rules, supa):
    out = versions.list_view("A", TOKEN)
    assert out["status"] == versions.OK and out["pending_count"] == 0
    (v,) = out["versions"]
    assert v["version_no"] == 2 and v["valid_from"] == "2026-11-25" and "snapshot" not in v
    assert "rules" not in v


def test_empty_list_and_lookup_failure_are_separated(rules, supa):
    supa["rows"] = []
    empty = versions.list_view("A", TOKEN)
    supa["fail"] = True
    offline = versions.list_view("A", TOKEN)
    # core list_versions_checked: 조회 성공 + 0건 / 조회 실패를 나눠 준다(12/05)
    assert empty["status"] == versions.EMPTY and "조회는 정상" in empty["message"]
    assert (
        offline["status"] == versions.UNREACHABLE
        and "기록이 없다는 뜻이 아닙니다" in offline["message"]
    )


def test_unavailable_without_token_or_settings(rules, supa, monkeypatch):
    assert versions.list_view("A", None)["status"] == versions.UNAVAILABLE
    monkeypatch.setenv("SUPABASE_URL", "")
    get_settings.cache_clear()
    assert versions.list_view("A", TOKEN)["status"] == versions.UNAVAILABLE
    assert supa["gets"] == []


def test_new_shipper_unsupported(rules, supa):
    out = versions.list_view("S0003", TOKEN)
    assert out["status"] == versions.UNSUPPORTED_SHIPPER and supa["gets"] == []


def test_version_view_returns_period_changes_and_tables(rules, supa):
    out = versions.version_view("A", 11, TOKEN)
    assert out["status"] == versions.OK
    v = out["version"]
    assert v["changed"] == ROW["changed"] and v["valid_to"] is None
    assert len(v["snapshot"]["history"]["columns"]) == 26
    assert len(v["snapshot"]["item_sheet"]["columns"]) == 15


def test_other_shipper_version_hidden(rules, supa):
    supa["rows"] = [{**ROW, "id": 12, "shipper": "B사"}]
    out = versions.version_view("A", 12, TOKEN)
    assert out["status"] == versions.NOT_LOADED and out["version"] is None


def test_missing_or_offline_version_not_loaded(rules, supa):
    assert versions.version_view("A", 999, TOKEN)["status"] == versions.NOT_LOADED
    supa["fail"] = True
    assert versions.version_view("A", 11, TOKEN)["status"] == versions.NOT_LOADED


def test_current_view_reads_only(rules, supa):
    r = HistoryRow(row_id="r1", shipper_id="A")
    r.set_ai("B/L Number", "BLNOW1")
    r.cells["B/L Number"].final_value = "BLNOW1-FIX"
    work_db.save_rows([r])
    from app.a4_settings.engine.service import get_rules

    before_store = json.dumps(overrides.load(), sort_keys=True)
    out = versions.current_view("A", get_rules("A", rules), None)
    assert out["status"] == versions.OK and out["rules_since"] is None
    assert "mask_names" not in out["rules"]
    assert "BLNOW1-FIX" in json.dumps(out["snapshot"], ensure_ascii=False)
    assert json.dumps(overrides.load(), sort_keys=True) == before_store  # 설정 그대로
    assert work_db.get_row("r1").cells["B/L Number"].final_value == "BLNOW1-FIX"  # 행 그대로


def test_api_endpoints_read_only(rules, supa, monkeypatch):
    from fastapi.testclient import TestClient

    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    c = TestClient(app)
    base = "/api/settings/shippers/A/rule-versions"
    # 테스트에선 로그인을 끄므로 Supabase 토큰이 없다 → 이유를 알리고 조회하지 않음
    lst = c.get(base)
    assert lst.status_code == 200 and lst.json()["status"] == versions.UNAVAILABLE
    assert c.get(f"{base}/11").json()["status"] == versions.UNAVAILABLE
    cur = c.get(f"{base}/current")
    assert cur.status_code == 200 and cur.json()["status"] == versions.OK
    assert c.get("/api/settings/shippers/NOPE/rule-versions").status_code == 404
    assert supa["gets"] == []
    assert rule_versions.pending_count() == 0


def test_held_records_listed_and_viewable_without_supabase(rules, supa):
    from app.a4_settings.versions import held

    h = held.add(
        "A",
        pseudonym="A사",
        reasons=[held.START_UNKNOWN],
        started_at=None,
        valid_to=None,
        changed=[{"key": "color_check", "before": False, "after": True}],
        rules={"color_check": False},
        snapshot=SNAP,
    )
    out = versions.list_view("A", None)  # 로그인 없음이어도 PC 보관 기록은 보인다
    assert out["status"] == versions.UNAVAILABLE
    (item,) = out["held"]
    assert item["key"] == h["key"] and item["start_unknown"] is True and "snapshot" not in item
    one = versions.held_view("A", h["key"])
    assert one["status"] == versions.OK
    assert len(one["version"]["snapshot"]["history"]["columns"]) == 26
    assert (
        versions.held_view("B", h["key"])["status"] == versions.NOT_LOADED
    )  # 다른 화주 것은 안 보임
    assert supa["gets"] == []
