"""모델 자료 찾기가 기업 설정의 연결 폴더를 쓰는지(12/09) — 가짜 드라이브·임시 DATA_DIR, 가상 값만."""

import pytest

from app.a3_judge.model_docs import service
from app.a4_settings.drive_folders import store
from app.core.config import get_settings
from app.core.storage import drive, google_auth

DIR = drive.FOLDER_MIME
DOCS = service.MODEL_DOCS_DIR


def _tree(*tops):
    """tops: (이름, id). 각 화주 폴더 안에 자료 폴더 → TEST-RC-100 → 파일 1개."""
    t = {"ROOT": [{"id": i, "name": n, "mimeType": DIR} for n, i in tops]}
    for _, i in tops:
        t[i] = [{"id": f"{i}-d", "name": DOCS, "mimeType": DIR}]
        t[f"{i}-d"] = [{"id": f"{i}-m", "name": "TEST-RC-100", "mimeType": DIR}]
        t[f"{i}-m"] = [{"id": f"{i}-f", "name": "라벨.png", "mimeType": "image/png"}]
    return t


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "ROOT")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    (tmp_path / "data").mkdir()
    get_settings.cache_clear()
    monkeypatch.setattr(drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    tree: dict = {}
    monkeypatch.setattr(drive, "list_children", lambda fid, h: tree.get(fid, []))

    def no_create(*a, **k):
        raise AssertionError("폴더를 만들면 안 된다")

    monkeypatch.setattr(drive, "folder_path", no_create)
    yield tree
    get_settings.cache_clear()


def _link(sid, fid, label):
    data = store.load()
    data["folders"][sid] = {"folder_id": fid, "label": label, "saved_at": "2026-12-09T00:00:00"}
    store.save(data)


@pytest.mark.parametrize("name", ["A사", "A기업", "A"])
def test_each_compatible_name_found(fake, name):
    fake.update(_tree((name, "a")))
    out = service.find_model_docs("A", "TEST-RC-100")
    assert out["ok"] and out["path"] == f"{name}/{DOCS}/TEST-RC-100"
    assert out["folder_url"].endswith("/a-m")


def test_saved_link_used_even_if_a_sa_folder_exists(fake):
    fake.update(_tree(("A사", "a"), ("A기업", "g")))
    _link("A", "g", "A기업")
    out = service.find_model_docs("A", "TEST-RC-100")
    assert out["ok"] and out["path"].startswith("A기업/") and out["folder_url"].endswith("/g-m")


def test_duplicate_names_not_picked(fake):
    fake.update(_tree(("A사", "a"), ("A사", "a2")))
    out = service.find_model_docs("A", "TEST-RC-100")
    assert not out["ok"] and "여러 개" in out["reason"] and out["files"] == []


def test_missing_lists_candidates(fake):
    fake.update(_tree(("B사", "b")))
    out = service.find_model_docs("A", "TEST-RC-100")
    assert not out["ok"] and out["reason"] == "화주 폴더 없음(A사 또는 A기업 또는 A)"


def test_record_basis_still_works_in_linked_folder(fake):
    t = _tree(("A기업", "g"))
    t["g-d"].append({"id": "g-r", "name": "202300000101", "mimeType": DIR})
    t["g-r"] = [{"id": "g-rf", "name": "성적서.pdf", "mimeType": "application/pdf"}]
    fake.update(t)
    out = service.find_model_docs("A", "", "202300000101 (2023.04.25)")
    assert out["ok"] and out["basis"] == "record" and out["path"] == f"A기업/{DOCS}/202300000101"
