"""모델 자료 찾기 — 가짜 드라이브(네트워크 없음). 폴더를 만들지 않고 읽기만 하는지도 확인. 가상 값."""

import pytest

from app.a3_judge.model_docs import service
from app.core.config import get_settings
from app.core.storage import drive, google_auth

DIR = drive.FOLDER_MIME
TREE = {
    "ROOT": [
        {"id": "a", "name": "A사", "mimeType": DIR},
        {"id": "x", "name": "A", "mimeType": DIR},
        {"id": "done", "name": "처리완료", "mimeType": DIR},
    ],
    "a": [{"id": "docs", "name": "현품사진 및 한글표시 사항", "mimeType": DIR}],
    "x": [],
    "docs": [
        {"id": "m1", "name": "DEMO-M01", "mimeType": DIR},
        {"id": "m1f", "name": "DEMO-M01F", "mimeType": DIR},
    ],
    "m1": [
        {"id": "f1", "name": "DEMO-M01 현품사진.xlsx", "mimeType": "application/vnd.ms-excel"},
        {"id": "f2", "name": "수입신고서.json", "mimeType": "application/json"},
        {"id": "f3", "name": "정밀실적 202600000101", "mimeType": DIR},
        {"id": "f4", "name": "시험성적서.json", "mimeType": "application/json"},
        {"id": "f5", "name": "DEMO-M01 라벨.pdf", "mimeType": "application/pdf"},
    ],
}


@pytest.fixture()
def fake(monkeypatch):
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "ROOT")
    get_settings.cache_clear()
    monkeypatch.setattr(drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    monkeypatch.setattr(drive, "list_children", lambda fid, h: TREE.get(fid, []))
    monkeypatch.setattr(drive, "download", lambda fid, h: b"DATA-" + fid.encode())

    def no_create(*a, **k):
        raise AssertionError("폴더를 만들면 안 된다")

    monkeypatch.setattr(drive, "folder_path", no_create)
    yield
    get_settings.cache_clear()


def test_finds_model_folder_and_kinds(fake):
    out = service.find_model_docs("A", "demo-m01")
    assert out["ok"] and out["path"] == "A사/현품사진 및 한글표시 사항/DEMO-M01"
    kinds = {f["name"]: f["kind"] for f in out["files"]}
    assert kinds == {
        "DEMO-M01 현품사진.xlsx": "excel",
        "수입신고서.json": "import_decl",
        "정밀실적 202600000101": "precise",
        "시험성적서.json": "test_report",
        "DEMO-M01 라벨.pdf": "image",
    }


def test_exact_model_only(fake):
    out = service.find_model_docs("A", "DEMO-M0")
    assert not out["ok"] and out["reason"] == "이 모델의 자료 폴더 없음"


def test_shipper_folder_fallback_and_missing(fake):
    """'B사'가 없으면 이유만 돌려준다(새로 만들지 않음)."""
    out = service.find_model_docs("B", "DEMO-M01")
    assert not out["ok"] and "B사" in out["reason"]


def test_server_only_read_listed_files(fake):
    """원본은 서버 안에서만(목록으로 찾은 파일만). 화면으로 내보내는 API는 없다(담당자 요청 11/30)."""
    service.find_model_docs("A", "DEMO-M01")
    assert service.fetch_for_server("f1") == ("DEMO-M01 현품사진.xlsx", b"DATA-f1")
    assert service.fetch_for_server("not-listed") is None
    assert not hasattr(service, "download_model_doc")


def test_file_names_masked(fake, monkeypatch):
    """파일 이름에 화주명이 있으면 가린 이름만 화면에 준다. 서버 안 읽기는 원래 이름. 가상 이름."""
    monkeypatch.setattr(service, "all_names", lambda: ["DEMO-M01"])
    out = service.find_model_docs("A", "DEMO-M01")
    shown = {f["id"]: f["name"] for f in out["files"]}
    assert "DEMO-M01" not in shown["f1"] and "[화주]" in shown["f1"]
    assert service.fetch_for_server("f1")[0] == "DEMO-M01 현품사진.xlsx"


def test_no_download_route():
    """원본 내려받기 주소가 없어졌는지."""
    from app.main import app

    paths = {getattr(r, "path", "") for r in app.routes}
    assert not any("model-docs/file" in p for p in paths)


def test_not_connected(monkeypatch):
    monkeypatch.setattr(drive, "status", lambda: {"ok": False, "reason": "token.json 없음"})
    out = service.find_model_docs("A", "DEMO-M01")
    assert not out["ok"] and out["reason"] == "드라이브 미연결: token.json 없음"


def test_no_model_code():
    assert service.find_model_docs("A", "")["reason"].startswith("모델 코드가 없어")


def test_google_sheet_exported_as_excel(fake, monkeypatch):
    """구글 시트(드라이브에서 바로 열리지 않는 형식)는 엑셀로 내보내 받는다(core drive.download_doc)."""
    sheet = {
        "id": "g1",
        "name": "DEMO-M01 라벨",
        "mimeType": "application/vnd.google-apps.spreadsheet",
    }
    TREE["m1"].append(sheet)
    seen = {}

    def fake_doc(f):
        seen["f"] = f
        return f"{f['name']}.xlsx", b"XLSX"

    monkeypatch.setattr(drive, "download_doc", fake_doc)
    try:
        out = service.find_model_docs("A", "DEMO-M01")
        assert {f["id"]: f["kind"] for f in out["files"]}["g1"] == "excel"
        assert service.fetch_for_server("g1") == ("DEMO-M01 라벨.xlsx", b"XLSX")
        assert seen["f"]["mimeType"] == sheet["mimeType"]
    finally:
        TREE["m1"].remove(sheet)


def test_new_shipper_folder_by_alias(monkeypatch):
    """12/01: 새 화주(id S0001, 화면 이름 'C사')도 자료 드라이브 폴더를 별칭 + 사(C사)로 찾는다 — 12/08 'A사' 형식 하나로 통일."""
    from types import SimpleNamespace

    from app.a3_judge.model_docs import service as s

    monkeypatch.setattr(
        "app.a4_settings.engine.service.get_rules",
        lambda sid: SimpleNamespace(display_name="C사" if sid == "S0001" else "A사(가전)"),
    )
    assert s.shipper_folder_names("S0001") == ["C사"]
    assert s.shipper_folder_name("A") == "A사"



# --- 12/02 B사: 모델 폴더 대신 실적번호 폴더, 파일 이름 제각각 ---
B_TREE = {
    "ROOT": [{"id": "b", "name": "B사", "mimeType": DIR}],
    "b": [{"id": "bdocs", "name": "현품사진 및 한글표시 사항", "mimeType": DIR}],
    "bdocs": [
        {"id": "r1", "name": "202500000205", "mimeType": DIR},
        {"id": "r2", "name": "202500000202", "mimeType": DIR},
    ],
    "r1": [
        {"id": "j1", "name": "202500000205 수입신고서.json", "mimeType": "application/json"},
        {"id": "p1", "name": "BOWL 6 SET.pdf", "mimeType": "application/pdf"},
        {"id": "p2", "name": "MIST GREY BOWL-D 정밀(2).jpg", "mimeType": "image/jpeg"},
    ],
    "r2": [],
}


@pytest.fixture()
def fake_b(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "ROOT")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    monkeypatch.setattr(drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    monkeypatch.setattr(drive, "list_children", lambda fid, h: B_TREE.get(fid, []))
    yield
    get_settings.cache_clear()


def test_record_folder_ranks_by_name_then_memory(fake_b):
    from app.a3_judge.model_docs import photo_memory

    out = service.find_model_docs("B", "", "202500000205 (2025.03.10)", "MIST GREY BOWL-D")
    assert out["ok"] and out["basis"] == "record"
    assert out["files"][0]["id"] == "p2"  # 영문 제품명 낱말이 겹치는 것 먼저
    photo_memory.toggle("B", "", "p1", True)  # 담당자가 다른 파일을 고르면
    out = service.find_model_docs("B", "", "202500000205", "MIST GREY BOWL-D")
    assert out["files"][0]["id"] == "p1" and out["files"][0]["chosen"]


def test_record_folder_empty_or_missing(fake_b):
    assert (
        service.find_model_docs("B", "", "202500000202", "")["reason"]
        == "실적번호 폴더가 비어 있음"
    )
    got = service.find_model_docs("B", "", "202599999999", "")
    assert not got["ok"] and "실적번호 202599999999 폴더도 없음" in got["reason"]
    assert service.record_key("없음") == ""


def test_folder_name_ignores_spaces():
    """12/08: '현품사진 및 한글표시사항'(띄어쓰기 다름)도 같은 폴더로 본다."""
    from app.core.storage.drive import same_name

    assert same_name("현품사진 및 한글표시사항", "현품사진 및 한글표시 사항")
    assert same_name(" A사 ", "A사") and not same_name("A사", "B사")
