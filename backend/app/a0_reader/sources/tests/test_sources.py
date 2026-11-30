"""서류 가져오기(DB·드라이브): 폴더 묶기, 같은 파일 두 번 가져오지 않기, 연결 안 됨 이유.
Supabase·드라이브·판독은 가짜 함수로 바꿔 시험한다(실제 접속 없음, 가상 자료만)."""

import pytest

from app.a0_reader.sources import service


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon")
    monkeypatch.setenv(
        "READER_DB_IMPORT_ENABLED", "true"
    )  # DB 가져오기 시험(기본은 꺼짐, 아래 따로 시험)
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    yield local_db
    get_settings.cache_clear()


FILES = [
    {"path": "선적서류/A기업/1/CI.xlsx", "category": "shipping_docs", "doc_kind": "invoice",
     "shipper": "A기업", "ext": ".xlsx", "size": 10, "storage_path": "s1.xlsx"},
    {"path": "선적서류/A기업/1/BL.pdf", "category": "shipping_docs", "doc_kind": "bl",
     "shipper": "A기업", "ext": ".pdf", "size": 10, "storage_path": "s2.pdf"},
    {"path": "선적서류/A기업/2/CI.xlsx", "category": "shipping_docs", "doc_kind": "invoice",
     "shipper": "A기업", "ext": ".xlsx", "size": 10, "storage_path": "s3.xlsx"},
    {"path": "선적서류/A기업/2/시험성적서.pdf", "category": "shipping_docs", "doc_kind": "test_report",
     "shipper": "A기업", "ext": ".pdf", "size": 10, "storage_path": "s4.pdf"},
]  # fmt: skip


def _fake_upload(db):
    """process_upload 대신: documents 표에 서류 1줄씩만 넣고 folder_id를 돌려준다."""
    calls: list = []

    def run(sid, files, folder_id=None, save_to_drive=True):
        fid = folder_id or f"f{len(calls) + 1}"
        calls.append((sid, [n for n, _ in files], folder_id, save_to_drive))
        with db.transaction() as conn:
            for n, _ in files:
                conn.execute(
                    "insert into documents(doc_id, shipper_id, folder_id, doc_type, filename,"
                    " file_path, parsed) values (?, ?, ?, 'CI', ?, '', '{}')",
                    (f"{fid}-{n}", sid, fid, n),
                )
        return {"folder_id": fid, "bl_no": "BLTEST1", "created": ["r1"], "updated": [],
                "documents": [], "warnings": []}  # fmt: skip

    return run, calls


def _patch_db(monkeypatch, db):
    monkeypatch.setattr(service, "_db_token", lambda tok: "tok")
    monkeypatch.setattr(
        service.public_db, "select", lambda table, params, user_token=None, limit=1000: FILES
    )
    monkeypatch.setattr(
        service.public_db, "download_original", lambda sp, tok: f"bytes-{sp}".encode()
    )
    run, calls = _fake_upload(db)
    monkeypatch.setattr(service.rows_service, "process_upload", run)
    return calls


def test_db_groups_by_folder_and_skips_test_reports(db, monkeypatch):
    _patch_db(monkeypatch, db)
    out = service.db_shipments("A", None)
    assert out["ok"]
    keys = [s["key"] for s in out["shipments"]]
    assert keys == ["선적서류/A기업/1", "선적서류/A기업/2"]
    assert [f["name"] for f in out["shipments"][1]["files"]] == ["CI.xlsx"]  # 성적서는 탭 2
    assert out["shipments"][0]["label"] == "A기업 / 1"


def test_db_import_twice_does_not_duplicate(db, monkeypatch):
    calls = _patch_db(monkeypatch, db)
    first = service.db_import("A", ["선적서류/A기업/1"], None)
    assert first["results"][0]["status"] == "imported"
    assert calls[0][1] == ["CI.xlsx", "BL.pdf"] and calls[0][3] is True
    again = service.db_import("A", ["선적서류/A기업/1"], None)
    assert again["results"][0]["status"] == "skipped" and len(calls) == 1
    listed = service.db_shipments("A", None)["shipments"][0]
    assert listed["imported"] is True and listed["imported_files"] == 2


def test_same_file_from_upload_is_not_imported_again(db, monkeypatch):
    calls = _patch_db(monkeypatch, db)
    service.record("A", "upload", [("x/CI.xlsx", b"bytes-s3.xlsx")], "up1")
    with db.transaction() as conn:
        conn.execute(
            "insert into documents(doc_id, shipper_id, folder_id, doc_type, filename, file_path,"
            " parsed) values ('d', 'A', 'up1', 'CI', 'CI.xlsx', '', '{}')"
        )
    out = service.db_import("A", ["선적서류/A기업/2"], None)
    assert out["results"][0]["status"] == "skipped" and calls == []


def test_deleted_shipment_can_be_imported_again(db, monkeypatch):
    calls = _patch_db(monkeypatch, db)
    service.db_import("A", ["선적서류/A기업/1"], None)
    with db.transaction() as conn:
        conn.execute("delete from documents")
    out = service.db_import("A", ["선적서류/A기업/1"], None)
    assert out["results"][0]["status"] == "imported" and len(calls) == 2


def test_db_not_reachable_gives_reason(db, monkeypatch):
    def boom(tok):
        raise service.AppError("db_login", service.NO_DB, 503)

    monkeypatch.setattr(service, "_db_token", boom)
    out = service.db_shipments("A", None)
    assert out["ok"] is False and "SUPABASE_URL" in out["reason"]


def test_drive_not_connected(db, monkeypatch):
    monkeypatch.setattr(
        service.drive, "shipment_folders", lambda: ([], "드라이브 미연결: token.json 없음")
    )
    out = service.drive_shipments("A")
    assert out["ok"] is False and "token.json" in out["reason"]


def test_drive_lists_shipper_folders_and_imports_without_reupload(db, monkeypatch):
    items = [
        {"root": "inbox", "folder_id": "F1", "path": ["A", "새 서류", "BL1"],
         "files": [{"id": "g1", "name": "CI.xlsx", "mimeType": "x", "size": "3"}]},
        {"root": "inbox", "folder_id": "F2", "path": ["B", "새 서류", "BL2"],
         "files": [{"id": "g2", "name": "CI.xlsx", "mimeType": "x", "size": "3"}]},
    ]  # fmt: skip
    monkeypatch.setattr(service.drive, "shipment_folders", lambda: (items, ""))
    monkeypatch.setattr(service.drive, "roots", lambda: [("inbox", "접수 폴더", "R")])
    out = service.drive_shipments("A")
    assert [s["key"] for s in out["shipments"]] == ["F1"]
    assert out["shipments"][0]["label"] == "접수 폴더 › A / 새 서류 / BL1"
    assert len(service.drive_shipments("A", all_shippers=True)["shipments"]) == 2

    monkeypatch.setattr(service.drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(service.drive, "files_in", lambda fid: items[0]["files"])
    monkeypatch.setattr(service.drive, "download_doc", lambda f: (f["name"], b"drive-bytes"))
    run, calls = _fake_upload(db)
    monkeypatch.setattr(service.rows_service, "process_upload", run)
    res = service.drive_import("A", ["F1"], {"F1": "BL1"})
    assert res["results"][0]["status"] == "imported"
    assert calls[0][3] is False  # 드라이브에서 온 서류는 드라이브에 다시 올리지 않음
    assert service.drive_shipments("A")["shipments"][0]["imported"] is True


def test_llm_quota_error_sets_cooldown(monkeypatch):
    from app.core import llm

    class Quota(Exception):
        status_code = 429
        body = {"error": {"code": "insufficient_quota"}}

    assert "크레딧" in llm._classify_error(Quota("insufficient_quota"))
    monkeypatch.setattr(llm, "_problem", {"until": 0.0, "text": ""})
    assert llm.last_problem() == ""
