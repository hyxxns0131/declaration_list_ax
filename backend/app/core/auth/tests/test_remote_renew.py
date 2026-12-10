"""Supabase 토큰이 만료 가까우면 프로그램 세션 안에서 다시 받아 둔다(HS 12/09). 실제 토큰·접속 없음."""

import base64
import json
import time

from app.core.auth import service


def _jwt(exp: float) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"exp": int(exp)}).encode()).decode().rstrip("=")
    return f"h.{body}.s"


def test_token_exp_reads_payload():
    assert service._token_exp(_jwt(1234)) == 1234
    assert service._token_exp("not-a-jwt") is None and service._token_exp(None) is None


def test_fresh_token_kept(monkeypatch):
    called = []
    monkeypatch.setattr(service, "_supabase_login", lambda u, p: called.append(1) or "new")
    tok = _jwt(time.time() + 3000)
    assert service._renew_remote("h", tok) == tok and not called


def test_expiring_token_renewed(monkeypatch, tmp_path):
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    for k, v in {
        "SUPABASE_URL": "u",
        "SUPABASE_ANON_KEY": "k",
        "ADMIN_USERNAME": "a",
        "ADMIN_PASSWORD": "p",
    }.items():
        monkeypatch.setenv(k, v)
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    with local_db.transaction() as conn:
        conn.execute(
            "insert into sessions(token_hash, remote_token, expires_at) values ('h', 'old', '2999-01-01 00:00:00')"
        )
    monkeypatch.setattr(service, "_supabase_login", lambda u, p: "new-token")
    assert service._renew_remote("h", _jwt(time.time() + 60)) == "new-token"
    with local_db.transaction() as conn:
        assert (
            conn.execute("select remote_token from sessions where token_hash='h'").fetchone()[0]
            == "new-token"
        )
    get_settings.cache_clear()
