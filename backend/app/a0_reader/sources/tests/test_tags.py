"""서류 출처(구글 드라이브·직접 올림·DB) 표시와 DB 선적서류 가져오기 끄기 (HS 요청 11/30).
가상 자료만 쓴다. Supabase·드라이브·판독은 가짜 함수로 바꾼다(실제 접속 없음)."""

import pytest

from app.a0_reader.sources import service, tags
from app.core.schema.document import ParsedDocument


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("SUPABASE_URL", "https://example.invalid")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon")
    monkeypatch.delenv("READER_DB_IMPORT_ENABLED", raising=False)
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    yield local_db
    get_settings.cache_clear()


def _fake_upload(db, tmp_path):
    """process_upload 대신: 파일을 DATA_DIR에 저장하고 documents에 서류 1줄씩 넣는다."""
    from app.core.config import get_settings

    calls: list = []

    def run(sid, files, folder_id=None, save_to_drive=True):
        fid = folder_id or f"f{len(calls) + 1}"
        calls.append(fid)
        base = get_settings().data_path
        with db.transaction() as conn:
            for n, data in files:
                rel = f"uploads/{sid}/{fid}/{n}"
                (base / rel).parent.mkdir(parents=True, exist_ok=True)
                (base / rel).write_bytes(data)
                doc = ParsedDocument(
                    doc_id=f"{fid}-{n}", shipper_id=sid, folder_id=fid, doc_type="CI"
                )
                conn.execute(
                    "insert into documents(doc_id, shipper_id, folder_id, doc_type, filename,"
                    " file_path, parsed) values (?, ?, ?, 'CI', ?, ?, ?)",
                    (doc.doc_id, sid, fid, n, rel, doc.model_dump_json()),
                )
        return {"folder_id": fid, "bl_no": "", "created": [], "updated": [],
                "documents": [], "warnings": []}  # fmt: skip

    return run, calls


def test_db_import_is_off_by_default(env):
    with pytest.raises(service.AppError) as e:
        service.db_shipments("A", None)
    assert e.value.status == 409 and "드라이브" in e.value.message
    with pytest.raises(service.AppError):
        service.db_import("A", ["x"], None)
    st = service.sources_status(None)
    assert st["db"]["enabled"] is False and st["db"]["ok"] is False


def test_best_source_priority():
    assert tags.best({"db", "drive"}) == "drive"
    assert tags.best({"db", "upload"}) == "upload"
    assert tags.best({"db"}) == "db"
    assert tags.best(set()) == tags.UNKNOWN


def test_db_then_drive_switches_source_and_keeps_document(env, tmp_path, monkeypatch):
    monkeypatch.setenv("READER_DB_IMPORT_ENABLED", "true")
    from app.core.config import get_settings

    get_settings.cache_clear()
    run, calls = _fake_upload(env, tmp_path)
    monkeypatch.setattr(service.rows_service, "process_upload", run)
    first = service.import_files("A", "db", "A기업 / 1", [("db/CI.xlsx", "CI.xlsx", b"same")])
    assert first["status"] == "imported" and first["switched"] == 0
    assert tags.doc_sources(shipper_id="A") == {"f1-CI.xlsx": "db"}

    again = service.import_files("A", "drive", "A기업 / 1", [("g1", "CI.xlsx", b"same")])
    assert again["status"] == "skipped" and again["switched"] == 1
    assert calls == ["f1"]  # 서류를 새로 만들지 않음
    assert tags.doc_sources(shipper_id="A") == {"f1-CI.xlsx": "drive"}
    # 다시 가져와도 더 바뀌지 않음
    assert service.import_files("A", "drive", "x", [("g1", "CI.xlsx", b"same")])["switched"] == 0


def test_upload_source_and_unknown(env, tmp_path, monkeypatch):
    run, _ = _fake_upload(env, tmp_path)
    monkeypatch.setattr(service.rows_service, "process_upload", run)
    out = run("A", [("PL.xlsx", b"pl-bytes"), ("BL.pdf", b"bl-bytes")])
    service.record("A", "upload", [("f1/PL.xlsx", b"pl-bytes")], out["folder_id"])
    got = tags.doc_sources(shipper_id="A")
    assert got == {"f1-PL.xlsx": "upload", "f1-BL.pdf": tags.UNKNOWN}


def test_shipment_cards_carry_source(env, tmp_path, monkeypatch):
    from app.a0_reader.shipments import list_shipments

    run, _ = _fake_upload(env, tmp_path)
    run("A", [("CI.xlsx", b"ci")])
    service.record("A", "drive", [("g9", b"ci")], "f1")
    ships = list_shipments("A")
    assert ships[0]["documents"]["CI"]["source"] == "drive"
    assert ships[0]["doc_sources"] == ["drive"]


def test_drive_list_hides_photo_folders(env, monkeypatch):
    items = [
        {"root": "s", "folder_id": "F1", "path": ["A기업", "1"],
         "files": [{"id": "g1", "name": "CI.xlsx", "size": "1"}]},
        {"root": "s", "folder_id": "F2", "path": ["A기업", "현품사진 및 한글표시 사항", "M1"],
         "files": [{"id": "g2", "name": "p.jpg", "size": "1"}]},
    ]  # fmt: skip
    monkeypatch.setattr(service.drive, "shipment_folders", lambda: (items, ""))
    monkeypatch.setattr(service.drive, "roots", lambda: [("s", "선적서류 공유", "R")])
    keys = [s["key"] for s in service.drive_shipments("A", all_shippers=True)["shipments"]]
    assert keys == ["F1"]


def test_old_upload_without_record_is_not_imported_again(env, tmp_path, monkeypatch):
    """가져오기 기록이 없는 예전 서류(11/27 올린 것)도 원본 해시로 찾아 건너뛴다."""
    run, calls = _fake_upload(env, tmp_path)
    monkeypatch.setattr(service.rows_service, "process_upload", run)
    run("A", [("CI.xlsx", b"old-upload")])  # imports 기록 없이 저장만
    assert tags.doc_sources(shipper_id="A") == {"f1-CI.xlsx": tags.UNKNOWN}
    out = service.import_files("A", "drive", "x", [("g1", "CI.xlsx", b"old-upload")])
    assert out["status"] == "skipped" and out["folder_id"] == "f1" and out["switched"] == 0
    assert calls == ["f1"]
    assert tags.doc_sources(shipper_id="A") == {"f1-CI.xlsx": "drive"}


def test_required_docs_follow_shipper_settings(env, tmp_path, monkeypatch):
    """B기업처럼 입고리스트·현품사진을 받는 화주는 ① 카드가 그 서류도 빠진 서류로 센다(SAMC 피드백 11/30)."""
    from app.a0_reader import shipments

    monkeypatch.setattr(
        shipments, "_required", lambda sid: ["CI", "PL", "BL", "INTAKE_LIST", "PHOTO"]
    )
    run, _ = _fake_upload(env, tmp_path)
    run("B", [("CI.xlsx", b"ci-b")])
    s = shipments.list_shipments("B")[0]
    assert s["required"] == ["CI", "PL", "BL", "INTAKE_LIST", "PHOTO"]
    assert {"INTAKE_LIST", "PHOTO"} <= set(s["missing"])
    assert "입고리스트 자료 추가 필요" in s["missing_marks"]
    assert s["doc_states"]["PHOTO"] == "missing"
    assert s["status"] == "자료 추가 필요"


def test_photos_hidden_for_shippers_that_do_not_take_them(env, tmp_path, monkeypatch):
    """A기업처럼 현품사진을 건마다 받지 않는 화주는 사진이 ① 카드에 끼지 않는다(모델 자료에서 찾는다)."""
    from app.a0_reader import shipments

    monkeypatch.setattr(shipments, "_required", lambda sid: ["CI", "PL", "BL"])
    run, _ = _fake_upload(env, tmp_path)
    run("A", [("CI.xlsx", b"ci-a")])
    with env.transaction() as conn:
        doc = ParsedDocument(doc_id="p1", shipper_id="A", folder_id="f1", doc_type="PHOTO")
        conn.execute(
            "insert into documents(doc_id, shipper_id, folder_id, doc_type, filename, file_path,"
            " parsed) values ('p1', 'A', 'f1', 'PHOTO', 'p.jpg', 'x/p.jpg', ?)",
            (doc.model_dump_json(),),
        )
    s = shipments.list_shipments("A")[0]
    assert "PHOTO" not in s["documents"] and "PHOTO" not in s["doc_states"]


def test_remove_duplicates_keeps_oldest_and_repoints_rows(env, tmp_path, monkeypatch):
    """같은 원본이 두 번 들어온 서류는 먼저 들어온 것만 남기고, 행이 남은 서류를 가리키게 한다(HS 결정 11/30)."""
    from app.a0_reader.sources import dedupe
    from app.core.schema.history import HistoryRow
    from app.core.storage import work_db

    run, _ = _fake_upload(env, tmp_path)
    run("A", [("CI.xlsx", b"same-file")])  # f1 (먼저)
    run("A", [("CI.xlsx", b"same-file")])  # f2 (나중, 중복)
    with env.transaction() as conn:
        conn.execute("update documents set created_at = '2026-11-27' where folder_id = 'f1'")
    work_db.save_rows([HistoryRow(row_id="r1", shipper_id="A", source_doc_ids=["f2-CI.xlsx"])])
    assert dedupe.find_duplicates("A") == [("f1-CI.xlsx", ["f2-CI.xlsx"])]
    out = dedupe.remove_duplicates("A")
    assert out["deleted"] == 1 and out["documents_after"] == 1 and out["rows_repointed"] == 1
    assert work_db.get_row("r1").source_doc_ids == ["f1-CI.xlsx"]
    from app.core.config import get_settings

    assert (get_settings().data_path / "backup" / out["backup"] / "app.db").exists()
    assert dedupe.find_duplicates("A") == []
