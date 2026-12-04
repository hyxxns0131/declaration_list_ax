"""기업 설정 버전 기록(Supabase rule_versions, 추가만). 실제 Supabase에 접속하지 않는다."""

import httpx
import pytest

from app.core.config import get_settings
from app.core.storage import local_db, rule_versions


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "app.db"))
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon")
    get_settings.cache_clear()
    local_db.migrate()
    yield
    get_settings.cache_clear()


def _resp(status: int, body: object = None) -> httpx.Response:
    return httpx.Response(
        status, json=body if body is not None else [], request=httpx.Request("GET", "https://x")
    )


def _fake(monkeypatch, existing: list[dict], post_status: list[int] | None = None):
    sent: list[dict] = []
    statuses = list(post_status or [201])

    def get(url, params=None, headers=None, timeout=None):
        assert headers["Authorization"] == "Bearer user-token"
        return _resp(200, existing[:1])

    def post(url, json=None, headers=None, timeout=None):
        assert url.endswith("/rest/v1/rule_versions")
        assert headers["Authorization"] == "Bearer user-token"  # secret 키가 아니라 로그인 토큰
        sent.append(json)
        st = statuses.pop(0) if statuses else 201
        return _resp(st, [{"id": 7, **json}] if st < 300 else {"message": "x"})

    monkeypatch.setattr(rule_versions.httpx, "get", get)
    monkeypatch.setattr(rule_versions.httpx, "post", post)
    return sent


def _save(**kw):
    args = dict(
        name="A사 규칙 2026-11-25 ~ 2026-12-03",
        valid_from="2026-11-25",
        valid_to="2026-12-03",
        changed=[{"key": "group_by_color", "before": False, "after": True}],
        rules={"group_by_color": True},
        snapshot={"shipper": "A사", "history": {"rows": []}},
        user_token="user-token",
    )
    args.update(kw)
    return rule_versions.save_version("A", **args)


def test_first_version_is_1_and_audited(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    res = _save()
    assert res == {"ok": True, "version_no": 1}
    assert sent[0]["shipper"] == "A사" and sent[0]["version_no"] == 1
    with local_db.transaction() as conn:
        row = conn.execute(
            "select action, target from audit_log order by rowid desc limit 1"
        ).fetchone()
    assert (row["action"], row["target"]) == ("rule_version_saved", "A사#1")


def test_next_number_and_retry_on_conflict(monkeypatch):
    sent = _fake(
        monkeypatch,
        existing=[{"version_no": 4, "created_at": "2026-12-01T09:00:00+00:00"}],
        post_status=[409, 201],
    )
    res = _save()
    assert res["ok"] and res["version_no"] == 5 and len(sent) == 2


def test_no_token_or_bad_dates_does_not_send(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    assert not _save(valid_from="2026-12-03", valid_to="2026-12-01")["ok"]
    assert not rule_versions.save_version(
        "A기업",
        name="x",
        valid_from="2026-12-01",
        valid_to=None,
        changed=[],
        rules={},
        snapshot={},
        user_token="user-token",
    )["ok"]
    assert sent == []


def test_expired_login_is_reported_not_raised(monkeypatch):
    _fake(monkeypatch, existing=[], post_status=[401])
    res = _save()
    assert res["ok"] is False and res["queued"] and "로그인" in res["reason"]
    assert rule_versions.pending_count() == 1


def test_contacts_are_masked_before_sending(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    _save(snapshot={"shipper": "A사", "memo": "담당 TEL: 02-123-4567"})
    assert "02-123-4567" not in str(sent[0]) and sent[0]["shipper"] == "A사"


def test_defaults(monkeypatch):
    _fake(monkeypatch, existing=[{"version_no": 2, "created_at": "2026-11-25T03:00:00+00:00"}])
    assert rule_versions.next_valid_from("A", "user-token", "2026-12-03") == "2026-11-25"
    assert (
        rule_versions.default_name("A", "2026-11-25", "2026-12-03")
        == "A사 규칙 2026-11-25 ~ 2026-12-03"
    )
    assert rule_versions.default_name("B", "2026-12-03", None) == "B사 규칙 2026-12-03 ~"


def test_no_update_or_delete_functions():
    """추가만: 고치기·지우기 함수를 두지 않는다(정리는 PM만)."""
    names = {n for n in dir(rule_versions) if not n.startswith("_")}
    assert not any(n.startswith(("update", "delete", "remove", "patch")) for n in names)


def test_offline_is_queued_then_sent_first_in_order(monkeypatch):
    def down(*a, **kw):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(rule_versions.httpx, "get", down)
    monkeypatch.setattr(rule_versions.httpx, "post", down)
    assert _save(name="첫 번째")["queued"]
    assert _save(name="두 번째", user_token=None)["queued"]  # 로그인 정보 없음도 보관
    assert rule_versions.pending_count() == 2

    sent = _fake(monkeypatch, existing=[])
    res = _save(name="세 번째")
    assert res["ok"] and rule_versions.pending_count() == 0
    assert [b["name"] for b in sent] == ["첫 번째", "두 번째", "세 번째"]


def test_sensitive_values_are_stripped(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    drive_like = "1AbCdEfGhIjKlMnOpQrStUvWxYz0123456"
    _save(
        rules={
            "inbox_folder_id": "x",
            "alert_email": "someone@example.com",
            "nested": [
                {"sheet_id": "y"},
                {"note": f"https://docs.google.com/spreadsheets/d/{drive_like}/edit"},
            ],
            "raw": drive_like,
            "max_rows_per_declaration": 5,
        },
        snapshot={"shipper": "A사", "history": {"rows": [["BLTEST001", "26VSTR101010001"]]}},
    )
    body = str(sent[0])
    assert drive_like not in body and "someone@example.com" not in body and "'x'" not in body
    assert sent[0]["rules"]["max_rows_per_declaration"] == 5
    assert "26VSTR101010001" in body and "BLTEST001" in body  # 화물관리번호·B/L은 남김


def test_start_time_kept_and_day_filled(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    res = _save(valid_from=None, started_at="2026-11-25T14:05:09+09:00")
    assert res["ok"]
    assert sent[0]["started_at"] == "2026-11-25T14:05:09+09:00"
    assert sent[0]["valid_from"] == "2026-11-25" and sent[0]["start_unknown"] is False


def test_start_time_needs_timezone(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    assert not _save(valid_from=None, started_at="2026-11-25T14:05:09")["ok"]
    assert sent == []


def test_start_unknown_is_sent_without_any_date(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    res = _save(valid_from=None, name=rule_versions.default_name("A", None, "2026-12-03"))
    assert res["ok"]
    assert sent[0]["start_unknown"] is True
    assert sent[0]["valid_from"] is None and sent[0]["started_at"] is None
    assert sent[0]["name"] == "A사 규칙 시작일 미상 ~ 2026-12-03"


def test_new_shipper_uses_alias_not_internal_id(monkeypatch):
    sent = _fake(monkeypatch, existing=[])
    res = rule_versions.save_version(
        "S0003",
        alias="C사",
        name="C사 규칙",
        valid_from="2026-12-01",
        valid_to=None,
        changed=[],
        rules={},
        snapshot={"shipper": "C사"},
        user_token="user-token",
    )
    assert res["ok"] and sent[0]["shipper"] == "C사"
    assert "S0003" not in str(sent[0])
    # 가명 없이 새 화주, 형식이 틀린 가명은 보내지 않는다
    for alias in (None, "C기업", "ABCD사"):
        bad = rule_versions.save_version(
            "S0003",
            alias=alias,
            name="x",
            valid_from="2026-12-01",
            valid_to=None,
            changed=[],
            rules={},
            snapshot={},
            user_token="user-token",
        )
        assert not bad["ok"] and not bad.get("queued")
    assert len(sent) == 1


def test_list_checked_tells_empty_from_failure(monkeypatch):
    _fake(monkeypatch, existing=[])
    assert rule_versions.list_versions_checked("A", "user-token") == {"ok": True, "rows": []}
    assert not rule_versions.list_versions_checked("A", None)["ok"]

    def down(*a, **kw):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(rule_versions.httpx, "get", down)
    out = rule_versions.list_versions_checked("A", "user-token")
    assert out["ok"] is False and out["rows"] == [] and out["reason"]
    assert rule_versions.list_versions("A", "user-token") == []

    monkeypatch.setattr(
        rule_versions.httpx, "get", lambda *a, **kw: _resp(401, {"message": "jwt expired"})
    )
    assert "로그인" in rule_versions.list_versions_checked("A", "user-token")["reason"]


# --- 마지막 날 수정 줄(HS 결정 12/04): 원래 줄은 그대로, 한 줄 추가 ---
VER = {
    "id": 11,
    "shipper": "A사",
    "kind": "version",
    "version_no": 3,
    "name": "A사 규칙 2026-11-25 ~ 2026-12-03",
    "valid_from": "2026-11-25",
    "started_at": None,
    "start_unknown": False,
    "valid_to": "2026-12-03",
}


def test_with_fixes_uses_latest_and_keeps_history():
    fixes = [
        {"id": 2, "corrects": 11, "valid_to": "2026-12-06", "created_at": "2026-12-05T10:00"},
        {"id": 1, "corrects": 11, "valid_to": "2026-12-05", "created_at": "2026-12-04T10:00"},
        {"id": 3, "corrects": 99, "valid_to": "2026-12-09", "created_at": "2026-12-06T10:00"},
    ]
    got = rule_versions.with_fixes(VER, fixes)
    assert got["valid_to"] == "2026-12-06" and got["valid_to_original"] == "2026-12-03"
    assert [f["valid_to"] for f in got["valid_to_fixes"]] == ["2026-12-05", "2026-12-06"]
    plain = rule_versions.with_fixes(VER, [])
    assert plain["valid_to"] == "2026-12-03" and plain["valid_to_fixes"] == []


def test_fix_valid_to_appends_end_fix_row(monkeypatch):
    sent: list[dict] = []

    def get(url, params=None, headers=None, timeout=None):
        if params.get("kind") == "eq.end_fix":
            return _resp(200, [])
        return _resp(200, [VER])

    def post(url, json=None, headers=None, timeout=None):
        sent.append(json)
        return _resp(201, [])

    monkeypatch.setattr(rule_versions.httpx, "get", get)
    monkeypatch.setattr(rule_versions.httpx, "post", post)
    assert (
        rule_versions.fix_valid_to("A", 11, "2026-11-01", "user-token")["ok"] is False
    )  # 시작일 앞
    assert sent == []
    res = rule_versions.fix_valid_to("A", 11, "2026-12-06", "user-token")
    assert res == {"ok": True, "valid_to": "2026-12-06"}
    (row,) = sent
    assert row["kind"] == "end_fix" and row["corrects"] == 11 and row["version_no"] is None
    assert row["valid_from"] == "2026-11-25" and row["valid_to"] == "2026-12-06"
    assert (
        rule_versions.fix_valid_to("B", 11, "2026-12-06", "user-token")["ok"] is False
    )  # 다른 화주
    assert rule_versions.fix_valid_to("A", 11, "12/06", "user-token")["ok"] is False
