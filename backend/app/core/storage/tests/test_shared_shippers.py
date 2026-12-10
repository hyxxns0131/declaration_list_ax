"""화주 공유 표(public_db: list_shared_shippers·create_shipper·save_shipper_settings) — Supabase는 가짜 응답."""

import httpx
import pytest

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import public_db


@pytest.fixture(autouse=True)
def _env(monkeypatch):
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon")
    monkeypatch.setenv("SHIPPER_CODE_PEPPER", "test-pepper")
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def _resp(status: int, body: object = None, text: str = "") -> httpx.Response:
    req = httpx.Request("POST", "https://example.supabase.co/x")
    if body is not None:
        return httpx.Response(status, json=body, request=req)
    return httpx.Response(status, text=text, request=req)


def test_code_hmac_normalizes_and_hides_original():
    a = public_db.code_hmac(" ab12 345 ")
    assert a == public_db.code_hmac("AB12345")
    assert "AB12345" not in a and len(a) == 64


def test_code_hmac_needs_pepper(monkeypatch):
    monkeypatch.setenv("SHIPPER_CODE_PEPPER", "")
    get_settings.cache_clear()
    with pytest.raises(AppError) as e:
        public_db.code_hmac("X1")
    assert e.value.code == "pepper_not_set"


def test_needs_login_token():
    with pytest.raises(AppError) as e:
        public_db.list_shared_shippers(None)
    assert e.value.status == 401


def test_list_flattens_settings(monkeypatch):
    seen = {}

    def fake_get(url, params, headers, timeout):
        seen["url"], seen["params"], seen["auth"] = url, params, headers["Authorization"]
        return _resp(
            200,
            [
                {
                    "shipper_id": "A",
                    "alias": "A",
                    "shipper_name": "A사(가전)",
                    "status": "active",
                    "shipper_settings": {
                        "revision": 3,
                        "values": {"x": 1},
                        "unset": [],
                        "exceptions": [],
                    },
                },
                {
                    "shipper_id": "S0003",
                    "alias": "C",
                    "shipper_name": "새 화주",
                    "status": "active",
                    "shipper_settings": None,
                },
            ],
        )

    monkeypatch.setattr(public_db.httpx, "get", fake_get)
    rows = public_db.list_shared_shippers("tok")
    assert seen["url"].endswith("/rest/v1/shippers") and seen["auth"] == "Bearer tok"
    assert seen["params"]["status"] == "eq.active" and "code_hmac" not in seen["params"]["select"]
    assert rows[0]["settings"]["revision"] == 3 and rows[1]["settings"]["revision"] == 0
    assert "shipper_settings" not in rows[0]


def test_list_before_migration_is_not_ready(monkeypatch):
    monkeypatch.setattr(
        public_db.httpx, "get", lambda *a, **k: _resp(404, text="relation does not exist")
    )
    with pytest.raises(AppError) as e:
        public_db.list_shared_shippers("tok")
    assert e.value.code == "shared_not_ready"


def test_create_sends_hmac_not_code(monkeypatch):
    sent = {}

    def fake_post(url, json, headers, timeout):
        sent["url"], sent["json"] = url, json
        return _resp(200, [{"shipper_id": "S0003", "alias": "C", "existing": False}])

    monkeypatch.setattr(public_db.httpx, "post", fake_post)
    out = public_db.create_shipper("AB12345", " 새 화주 ", "tok", created_by="KHS")
    assert out == {"shipper_id": "S0003", "alias": "C", "existing": False}
    assert sent["url"].endswith("/rest/v1/rpc/create_shipper")
    assert sent["json"]["p_code_hmac"] == public_db.code_hmac("AB12345")
    assert "AB12345" not in str(sent["json"]) and sent["json"]["p_shipper_name"] == "새 화주"


def test_create_existing(monkeypatch):
    monkeypatch.setattr(
        public_db.httpx,
        "post",
        lambda *a, **k: _resp(200, [{"shipper_id": "S0003", "alias": "C", "existing": True}]),
    )
    assert public_db.create_shipper("AB12345", "x", "tok")["existing"] is True


def test_save_ok_and_conflict(monkeypatch):
    monkeypatch.setattr(
        public_db.httpx, "post", lambda *a, **k: _resp(200, [{"revision": 4, "conflict": False}])
    )
    assert public_db.save_shipper_settings("A", 3, {"x": 1}, [], [], "tok") == 4
    monkeypatch.setattr(
        public_db.httpx, "post", lambda *a, **k: _resp(200, [{"revision": 5, "conflict": True}])
    )
    with pytest.raises(public_db.SharedConflict) as e:
        public_db.save_shipper_settings("A", 3, {}, [], [], "tok")
    assert e.value.status == 409 and e.value.revision == 5


def test_rpc_errors(monkeypatch):
    cases = [
        (404, "", "shared_not_ready"),
        (401, "", "supabase_login"),
        (400, '{"message":"not_found"}', "shipper_not_found"),
    ]
    for status, text, code in cases:
        monkeypatch.setattr(
            public_db.httpx, "post", lambda *a, _s=status, _t=text, **k: _resp(_s, text=_t)
        )
        with pytest.raises(AppError) as e:
            public_db.save_shipper_settings("Z", 1, {}, [], [], "tok")
        assert e.value.code == code

    def boom(*a, **k):
        raise httpx.ConnectError("x")

    monkeypatch.setattr(public_db.httpx, "post", boom)
    with pytest.raises(AppError) as e:
        public_db.create_shipper("A1", "x", "tok")
    assert e.value.code == "supabase_offline"
