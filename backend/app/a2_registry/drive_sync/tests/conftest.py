"""drive_sync 시험은 실제 드라이브에 닿으면 안 된다(12/10: 가짜 없이 새 경로가 실제 연습 드라이브에 쓴 일 뒤 추가).
httpx 요청과 구글 토큰을 막아 실수로 닿으면 바로 실패하게 한다."""

import httpx
import pytest


@pytest.fixture(autouse=True)
def _no_real_drive(monkeypatch):
    def blocked(*args, **kwargs):
        raise AssertionError("시험에서 실제 드라이브 요청 금지")

    for name in ("get", "post", "patch", "delete", "request"):
        monkeypatch.setattr(httpx, name, blocked)
    monkeypatch.setattr(httpx.Client, "send", blocked)
    from app.core.storage import google_auth

    monkeypatch.setattr(google_auth, "headers", lambda *a, **k: {})
