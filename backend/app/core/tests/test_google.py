"""구글 드라이브 API. 네트워크 없이 가짜 응답만 쓴다. 가상 값만."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.core.storage import google_auth


@pytest.fixture()
def env(tmp_path, monkeypatch):
    token = tmp_path / "token.json"
    token.write_text(
        json.dumps(
            {
                "token": "fake-token",
                "refresh_token": "fake-refresh",
                "expiry": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            }
        ),
        encoding="utf-8",
    )
    for k, v in {
        "DATA_DIR": str(tmp_path),
        "AUTH_ENABLED": "false",  # 자동 테스트에서만 (RULES 7-4)
        "GOOGLE_TOKEN_FILE": str(token),
        "GOOGLE_CREDENTIALS_FILE": str(tmp_path / "none.json"),
        "GOOGLE_CLIENT_ID": "",
        "GOOGLE_CLIENT_SECRET": "",
        "DRIVE_INBOX_FOLDER_ID": "TEST-FOLDER",
    }.items():
        monkeypatch.setenv(k, v)
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def fake(monkeypatch, payload, status=200, seen=None):
    def _req(method, url, **kw):
        if seen is not None:
            seen.append((method, url, kw))
        return httpx.Response(status, json=payload, request=httpx.Request(method, url))

    monkeypatch.setattr(httpx, "request", _req)


# --- client_config: .env 우선, 없으면 파일, 둘 다 없으면 None ---
def test_client_config_from_env(env, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "x.apps.googleusercontent.com")
    monkeypatch.setenv("GOOGLE_CLIENT_SECRET", "s")
    get_settings.cache_clear()
    cfg = google_auth.client_config()
    assert cfg["installed"]["client_id"] == "x.apps.googleusercontent.com"
    assert cfg["installed"]["redirect_uris"] == ["http://localhost:8080/"]


def test_client_config_file_fallback(env, monkeypatch):
    f = env / "cred.json"
    f.write_text(json.dumps({"installed": {"client_id": "file-id"}}), encoding="utf-8")
    monkeypatch.setenv("GOOGLE_CREDENTIALS_FILE", str(f))
    get_settings.cache_clear()
    assert google_auth.client_config()["installed"]["client_id"] == "file-id"


def test_client_config_none(env):
    assert google_auth.client_config() is None


# --- API ---
def test_api_status_hides_ids(env):
    from app.main import app

    body = TestClient(app).get("/api/core/google/status").json()
    assert body["login"]["ok"] is True and body["folders"]["inbox"]["ok"] is True
    assert "sheets" not in body and "law" not in body["folders"]
    assert "TEST-FOLDER" not in json.dumps(body)


def test_api_read_and_drive(env, monkeypatch):
    from app.main import app

    c = TestClient(app)
    assert c.get("/api/core/google/sheets/history", params={"range": "A1"}).status_code == 404

    def _get(url, **kw):
        files = [
            {"id": "f1", "name": "BL-DEMO-1", "mimeType": "application/vnd.google-apps.folder"}
        ]
        return httpx.Response(200, json={"files": files}, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", _get)
    got = c.get("/api/core/google/drive/inbox").json()
    assert got["items"] == [{"name": "BL-DEMO-1", "is_folder": True}]
    assert c.get("/api/core/google/drive/law").status_code == 404
