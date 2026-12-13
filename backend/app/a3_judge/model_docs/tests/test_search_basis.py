"""자료 폴더 검색 기준(JUJ 설정 folder_search_basis) → find_model_docs 찾는 순서. 가짜 드라이브(네트워크 없음), 가상 값.

확인: 둘 다 있으면 설정 기준 우선 / 우선 폴더가 없으면 다른 기준 / 모델번호 없이 실적번호만 /
설정 없음(None) = 예전 순서 / 번호 없음·폴더 없음 / 두 기준을 섞지 않음 / 다른 화주 폴더는 보지 않음.
"""

import pytest

from app.a3_judge.model_docs import service
from app.a4_settings.engine import service as engine
from app.core.config import get_settings
from app.core.storage import drive, google_auth

DIR = drive.FOLDER_MIME
MODEL = "DEMO-M01"
REC = "202600000101"
OTHER_REC = "202600000909"  # 다른 화주(B기업) 폴더에만 있는 실적번호
TREE = {
    "ROOT": [
        {"id": "a", "name": "A사", "mimeType": DIR},
        {"id": "b", "name": "B사", "mimeType": DIR},
    ],
    "a": [
        {"id": "adocs", "name": "현품사진 및 한글표시 사항", "mimeType": DIR},
        {
            "id": "rtop",
            "name": "202600000202",
            "mimeType": DIR,
        },  # 화주 폴더 바로 아래 실적번호 폴더
    ],
    "adocs": [
        {"id": "mf", "name": MODEL, "mimeType": DIR},
        {"id": "rf", "name": REC, "mimeType": DIR},
        {"id": "mo", "name": "DEMO-M09", "mimeType": DIR},  # 모델 폴더만 있는 모델
    ],
    "mf": [{"id": "m_file", "name": "DEMO-M01 라벨.pdf", "mimeType": "application/pdf"}],
    "rf": [
        {"id": "r_file", "name": "202600000101 수입신고서.json", "mimeType": "application/json"}
    ],
    "mo": [{"id": "mo_file", "name": "DEMO-M09 현품사진.jpg", "mimeType": "image/jpeg"}],
    "rtop": [{"id": "t_file", "name": "BOWL SET.pdf", "mimeType": "application/pdf"}],
    "b": [{"id": "bdocs", "name": "현품사진 및 한글표시 사항", "mimeType": DIR}],
    "bdocs": [{"id": "bo", "name": OTHER_REC, "mimeType": DIR}],
    "bo": [{"id": "b_file", "name": "다른 화주 자료.pdf", "mimeType": "application/pdf"}],
}


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "ROOT")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    monkeypatch.setattr(drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    read: list[str] = []

    def children(fid, h):
        read.append(fid)
        return TREE.get(fid, [])

    monkeypatch.setattr(drive, "list_children", children)

    def no_write(*a, **k):
        raise AssertionError("드라이브에 쓰면 안 된다")

    monkeypatch.setattr(drive, "folder_path", no_write)
    yield read
    get_settings.cache_clear()


def _basis(monkeypatch, value):
    monkeypatch.setattr(engine, "folder_search_basis", lambda shipper_id, *a, **k: value)


def _ids(out):
    return [f["id"] for f in out["files"]]


def test_real_settings_order_a_model_b_record(monkeypatch):
    # 저장소 규칙(rules/shippers/A.json·B.json)을 읽는다 — 화주 이름을 코드에 쓰지 않음.
    # 이 PC 화면에서 저장한 값(DATA_DIR)은 빼고 본다(실행 PC 설정에 따라 결과가 바뀌지 않게)
    from app.a4_settings.engine import service as engine_service

    monkeypatch.setattr(engine_service, "saved_values", lambda *a, **k: {})
    assert service.search_order("A") == ("model", "record")
    assert service.search_order("B") == ("record", "model")


@pytest.mark.parametrize(
    ("value", "basis", "files"),
    [("model", "model", ["m_file"]), ("record", "record", ["r_file"]), (None, "model", ["m_file"])],
)
def test_both_folders_exist_setting_decides(fake, monkeypatch, value, basis, files):
    _basis(monkeypatch, value)
    out = service.find_model_docs("A", MODEL, REC)
    assert out["ok"] and out["basis"] == basis
    assert _ids(out) == files  # 한 폴더의 자료만(두 기준을 섞지 않음)


def test_record_first_falls_back_to_model_folder(fake, monkeypatch):
    _basis(monkeypatch, "record")
    out = service.find_model_docs("A", "DEMO-M09", "202699999999")  # 실적번호 폴더 없음
    assert out["ok"] and out["basis"] == "model" and _ids(out) == ["mo_file"]


def test_model_first_falls_back_to_record_folder(fake, monkeypatch):
    _basis(monkeypatch, "model")
    out = service.find_model_docs("A", "DEMO-NONE", REC)  # 모델 폴더 없음
    assert out["ok"] and out["basis"] == "record" and _ids(out) == ["r_file"]
    # 자료 폴더 안에 없으면 화주 폴더 바로 아래 실적번호 폴더(기존 경로 유지)
    out = service.find_model_docs("A", "DEMO-NONE", "202600000202 (2026.01.02)")
    assert out["ok"] and out["basis"] == "record" and _ids(out) == ["t_file"]
    assert out["path"] == "A사/202600000202"


@pytest.mark.parametrize("value", ["record", "model", None])
def test_record_only_without_model(fake, monkeypatch, value):
    _basis(monkeypatch, value)
    out = service.find_model_docs("A", "", REC)
    assert out["ok"] and out["basis"] == "record" and _ids(out) == ["r_file"]


def test_no_numbers(fake, monkeypatch):
    _basis(monkeypatch, "record")
    out = service.find_model_docs("A", "", "")
    assert not out["ok"] and out["reason"] == "모델 코드가 없어 모델 자료를 찾지 않음"
    assert fake == []  # 드라이브를 읽지도 않음


def test_no_folders(fake, monkeypatch):
    _basis(monkeypatch, "record")
    out = service.find_model_docs("A", "DEMO-NONE", "202699999999")
    assert not out["ok"] and "이 모델의 자료 폴더 없음" in out["reason"]
    assert "실적번호 202699999999 폴더도 없음" in out["reason"]
    out = service.find_model_docs("A", "DEMO-NONE")
    assert not out["ok"] and out["reason"] == "이 모델의 자료 폴더 없음"


def test_other_shipper_folder_not_searched(fake, monkeypatch):
    _basis(monkeypatch, "record")
    out = service.find_model_docs("A", "", OTHER_REC)  # B기업 폴더에만 있는 번호
    assert not out["ok"]
    assert "b" not in fake and "bdocs" not in fake  # 다른 화주 폴더는 열지 않음


def test_setting_read_failure_keeps_old_order(fake, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("설정 파일 손상")

    monkeypatch.setattr(engine, "folder_search_basis", boom)
    out = service.find_model_docs("A", MODEL, REC)
    assert out["ok"] and out["basis"] == "model"


def test_found_docs_remembered(monkeypatch):
    """12/09: 한 번 찾은 자료 목록은 잠깐 기억 → 같은 행을 다시 열 때 드라이브를 다시 안 묻는다."""
    calls = []

    def fake(shipper_id, model, record_no="", name_en=""):
        calls.append(model)
        return {"ok": True, "basis": "model", "files": []}

    monkeypatch.setattr(service, "_find_model_docs", fake)
    service.find_model_docs("T", "M1")
    service.find_model_docs("T", "M1")
    service.find_model_docs("T", "M1", fresh=True)
    assert calls == ["M1", "M1"]
