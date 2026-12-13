"""배포(Vercel) 서명 세션: DB에 세션이 없어도(다른 서버·빈 /tmp) 로그인 상태가 유지된다(HS 12/13)."""

from app.core import config
from app.core.auth import service


def _settings(monkeypatch, secret="test-secret"):
    s = config.get_settings()
    monkeypatch.setattr(s, "auth_secret_key", secret)
    monkeypatch.setattr(s, "supabase_url", "")
    monkeypatch.setattr(s, "supabase_anon_key", "")
    return s


def test_signed_token_valid_without_db(monkeypatch):
    _settings(monkeypatch)
    tok = service._signed(int(service._now().timestamp()) + 3600)
    assert service.session(tok) == {"remote_token": None}


def test_signed_token_rejects_tamper_and_expiry(monkeypatch):
    _settings(monkeypatch)
    tok = service._signed(int(service._now().timestamp()) + 3600)
    assert service.session(tok[:-2] + "xx") is None
    assert service.session(service._signed(int(service._now().timestamp()) - 1)) is None


def test_signed_token_needs_secret(monkeypatch):
    s = _settings(monkeypatch, secret="")
    monkeypatch.setattr(s, "admin_password", "")
    tok = service._signed(int(service._now().timestamp()) + 3600)
    assert service.session(tok) is None


def test_login_on_vercel_issues_signed_token(monkeypatch):
    s = _settings(monkeypatch)
    monkeypatch.setattr(config, "ON_VERCEL", True)
    monkeypatch.setattr(s, "admin_username", "u")
    monkeypatch.setattr(s, "admin_password", "p")
    tok, _ = service.login("u", "p")
    assert tok.startswith(service.SIGNED_PREFIX)
    assert service.session(tok) is not None


def test_signed_token_falls_back_to_admin_password(monkeypatch):
    s = _settings(monkeypatch, secret="")
    monkeypatch.setattr(s, "admin_password", "pw")
    tok = service._signed(int(service._now().timestamp()) + 3600)
    assert service.session(tok) == {"remote_token": None}
