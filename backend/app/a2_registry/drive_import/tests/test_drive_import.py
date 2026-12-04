"""드라이브 '현품 사진 및 라벨' → 등록. 가짜 드라이브(네트워크 없음), samples/registry/B 가상 JSON."""

from pathlib import Path

import pytest

from app.a2_registry.drive_import import service as di
from app.core.config import get_settings
from app.core.storage import drive, google_auth

SAMPLES = Path(__file__).resolve().parents[5] / "samples" / "registry" / "B"
F = drive.FOLDER_MIME


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "ROOT")
    get_settings.cache_clear()
    from app.core.storage import local_db

    local_db.migrate()
    files = {p.name: p.read_bytes() for p in SAMPLES.glob("*.json")}
    tree = {
        "ROOT": [{"id": "SB", "name": "B기업", "mimeType": F}],
        "SB": [{"id": "DOCS", "name": "현품 사진 및 라벨", "mimeType": F}],
        "DOCS": [{"id": "R1", "name": "202400000501", "mimeType": F}],
        "R1": [{"id": n, "name": n, "mimeType": "application/json"} for n in files]
        + [{"id": "IMG", "name": "사진.jpg", "mimeType": "image/jpeg"}],
    }
    monkeypatch.setattr(drive, "status", lambda: {"ok": True})
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    monkeypatch.setattr(drive, "list_children", lambda fid, h: tree.get(fid, []))
    monkeypatch.setattr(drive, "download_doc", lambda f: (f["name"], files[f["id"]]))
    yield files
    get_settings.cache_clear()


def test_imports_json_once(fake):
    out = di.import_from_drive("B", set())
    assert out["ok"] and out["found"] == len(fake) and out["new"] == len(fake)
    assert out["products"] >= 1
    import sqlite3

    db = sqlite3.connect(get_settings().path(get_settings().local_db_path))
    assert db.execute("select count(*) from products").fetchone()[0] == out["products"]
    assert db.execute("select count(*) from records").fetchone()[0] >= 1  # B사 시험성적서 → 실적
    again = di.import_from_drive("B", set())
    assert again["ok"] and again["new"] == 0  # 이미 가져온 파일은 다시 넣지 않음


def test_no_connection_reason(fake, monkeypatch):
    monkeypatch.setattr(google_auth, "headers", lambda: {})
    out = di.import_from_drive("B", set())
    assert not out["ok"] and "드라이브" in out["reason"]


def test_kind_by_name():
    assert di._kind("RC-100 수입신고서.json") == "수입신고서"
    assert di._kind("202400000501 시험성적서.pdf") == "시험성적서"
    assert di._kind("사진.jpg") is None
