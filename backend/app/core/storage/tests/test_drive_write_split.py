"""드라이브 읽기/쓰기 분리(11/30): 쓰기는 DRIVE_WRITE_FOLDER_ID(연습용 드라이브) 안에서만. 가짜 구글(네트워크 없음)."""

from pathlib import Path

import pytest

from app.core.config import get_settings
from app.core.storage import drive, google_auth


class Resp:
    def __init__(self, body):
        self._b = body

    def json(self):
        return self._b

    def raise_for_status(self):
        return None


@pytest.fixture()
def fake(monkeypatch):
    calls: list[tuple[str, dict]] = []
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    monkeypatch.setattr(google_auth, "configured", lambda: True)
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "READ-ONLY")
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "WRITE-ROOT")
    get_settings.cache_clear()

    def get(url, params=None, **kw):
        calls.append(("GET", params or {}))
        return Resp({"files": []})  # 아무 폴더도 없음

    def post(url, params=None, json=None, **kw):
        calls.append(("POST", {"json": json, "params": params}))
        return Resp({"id": "NEW-" + str(len(calls))})

    def patch(url, params=None, **kw):
        calls.append(("PATCH", params or {}))
        return Resp({"id": "x"})

    monkeypatch.setattr(drive.httpx, "get", get)
    monkeypatch.setattr(drive.httpx, "post", post)
    monkeypatch.setattr(drive.httpx, "patch", patch)
    yield calls
    get_settings.cache_clear()


def test_folders_created_only_under_write_root(fake):
    drive.folder_path(["A", "BLTEST001"])
    parents = [c[1]["json"]["parents"][0] for c in fake if c[0] == "POST"]
    assert parents[0] == "WRITE-ROOT" and "READ-ONLY" not in parents


def test_no_write_root_means_no_write(fake, monkeypatch):
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "")
    get_settings.cache_clear()
    assert drive.folder_path(["A"]) is None
    out = drive.upload(Path(__file__), "x.txt", ["A"])
    assert out["ok"] is False and "DRIVE_WRITE_FOLDER_ID" in out["reason"]
    assert drive.move_folder(["A", "x"], ["처리완료", "A"])["ok"] is False
    assert not [c for c in fake if c[0] in ("POST", "PATCH")]


def test_move_does_not_create_missing_source(fake):
    out = drive.move_folder(["A", "새 서류", "BL1"], ["A", "가져옴"])
    assert out["ok"] is False and "옮길 폴더 없음" in out["reason"]
    assert not [c for c in fake if c[0] in ("POST", "PATCH")]


def test_reads_still_use_read_root(fake):
    assert drive.status()["ok"] is True  # 읽기 상태는 접수 폴더 기준 그대로
