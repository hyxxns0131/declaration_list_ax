"""자료 폴더 검색 기준 [검색 확인] (가짜 드라이브만, 테스트 전용).

- 실제 드라이브·토큰은 쓰지 않는다: drive.status·google_auth.headers·drive.list_children을 가짜로 바꾸고,
  드라이브를 바꾸거나 내려받는 함수는 불리면 실패하게 막는다. 임시 DATA_DIR(a4 conftest)·가짜 폴더 ID만 쓴다.
- 실제 검색 함수(a3_judge.model_docs.find_model_docs)는 그대로 부른다(가짜는 드라이브 목록뿐).
"""

import httpx
import pytest
from fastapi.testclient import TestClient

from app.a3_judge.model_docs import service as model_docs
from app.a4_settings.folder_search_check import service
from app.a4_settings.shippers import service as shippers

FOLDER = service.drive.FOLDER_MIME
INBOX = "test-inbox-id"
DOCS = model_docs.MODEL_DOCS_DIR
SECRET_REAL = "실명회사"
REC_1 = "202300000001"
REC_2 = "202300000002"


def _folder(name, fid):
    return {"id": fid, "name": name, "mimeType": FOLDER}


def _file(name, fid):
    return {"id": fid, "name": name, "mimeType": "application/pdf"}


@pytest.fixture()
def env(monkeypatch):
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", INBOX)
    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    from app.core.config import get_settings

    get_settings.cache_clear()

    def boom(*a, **kw):
        raise AssertionError("드라이브 변경·다운로드 함수가 불렸습니다")

    for name in (
        "folder_path",
        "_find_or_create",
        "move_folder",
        "upload",
        "inbox_folders",
        "download",
        "download_doc",
    ):
        monkeypatch.setattr(service.drive, name, boom)
    monkeypatch.setattr(service.drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})
    monkeypatch.setattr(service.masking, "all_names", lambda: [SECRET_REAL])
    yield
    get_settings.cache_clear()


def _drive(monkeypatch, tree: dict[str, list[dict]]) -> list[str]:
    calls: list[str] = []

    def fake_list(folder_id, h):
        calls.append(folder_id)
        return list(tree.get(folder_id, []))

    monkeypatch.setattr(service.drive, "list_children", fake_list)
    return calls


def _tree() -> dict[str, list[dict]]:
    """A기업: 모델번호 폴더 2개(MODEL-100에 파일 2, MODEL-200 빈), B기업: 실적번호 폴더(REC_1 빈, REC_2 파일 1).
    다른 화주 폴더(C기업)는 열면 안 된다."""
    return {
        INBOX: [_folder("A기업", "a"), _folder("B기업", "b"), _folder("C기업", "c")],
        "a": [_folder(DOCS, "a-docs")],
        "a-docs": [
            _folder("MODEL-200", "a-m2"),
            _folder("MODEL-100", "a-m1"),
            _file("메모.pdf", "a-memo"),
        ],
        "a-m1": [_file("라벨.pdf", "a-f1"), _file(f"{SECRET_REAL} 사진.jpg", "a-f2")],
        "a-m2": [],
        "b": [_folder(DOCS, "b-docs")],
        "b-docs": [_folder(f"{REC_2} {SECRET_REAL}", "b-r2"), _folder(REC_1, "b-r1")],
        "b-r1": [],
        "b-r2": [_file("성적서.pdf", "b-f1")],
        "c": [_folder(DOCS, "c-docs")],
        "c-docs": [_folder("MODEL-100", "c-m1")],
    }


def _no_ids(out: dict) -> None:
    text = repr(out)
    for secret in (
        "a-",
        "b-r",
        "b-f",
        "test-inbox",
        SECRET_REAL,
        "라벨.pdf",
        "사진.jpg",
        "성적서.pdf",
    ):
        assert secret not in text


def test_model_basis_finds_saved_basis_folder_with_files(env, monkeypatch):
    calls = _drive(monkeypatch, _tree())
    out = service.check("A")  # A.json: model
    assert out["status"] == "ok" and out["ok"] is True
    assert out["basis"] == "model" and out["returned_basis"] == "model"
    assert (
        out["sample_kind"] == "model" and out["sample"] == "MODEL-100"
    )  # 이름순 첫 모델번호 폴더 1개
    assert out["folder_found"] is True and out["file_count"] == 2 and out["empty"] is False
    assert "c" not in calls and "c-docs" not in calls  # 다른 화주 폴더는 열지 않음
    assert "a-m2" not in calls  # 전체 폴더를 돌지 않음(고른 폴더 1개만)
    _no_ids(out)


def test_record_basis_empty_folder_is_found_but_no_files(env, monkeypatch):
    _drive(monkeypatch, _tree())
    out = service.check("B")  # B.json: record
    assert out["status"] == "ok" and out["returned_basis"] == "record"
    assert out["sample"] == REC_1  # 이름순 첫 실적번호 폴더
    assert out["folder_found"] is True and out["file_count"] == 0 and out["empty"] is True
    _no_ids(out)


def test_record_folder_directly_under_shipper_folder(env, monkeypatch):
    tree = _tree()
    tree["b-docs"] = [_folder("SOME-MODEL", "b-m")]
    tree["b"] = [_folder(DOCS, "b-docs"), _folder(REC_2, "b-r2")]
    _drive(monkeypatch, tree)
    out = service.check("B")
    assert out["status"] == "ok" and out["returned_basis"] == "record" and out["file_count"] == 1


def test_sample_name_masks_real_shipper_name(env, monkeypatch):
    tree = _tree()
    tree["b-docs"] = [_folder(f"{REC_2} {SECRET_REAL}", "b-r2")]
    _drive(monkeypatch, tree)
    out = service.check("B")
    assert out["status"] == "ok" and SECRET_REAL not in str(out["sample"])


def test_without_mask_list_sample_name_not_sent(env, monkeypatch):
    monkeypatch.setattr(service.masking, "all_names", lambda: [])
    _drive(monkeypatch, _tree())
    out = service.check("A")
    assert out["status"] == "ok" and out["sample"] is None


def test_unset_basis_does_not_touch_drive(env, monkeypatch):
    calls = _drive(monkeypatch, _tree())
    sid = shippers.create_shipper("TEST000000009", "D")["settings"]["shipper_id"]
    out = service.check(sid)
    assert out["status"] == "basis_not_set" and out["ok"] is False and calls == []


def test_no_folder_of_saved_basis(env, monkeypatch):
    tree = _tree()
    tree["a-docs"] = [_folder(REC_1, "a-r1")]  # A(model)인데 실적번호 폴더만 있음
    _drive(monkeypatch, tree)
    out = service.check("A")
    assert out["status"] == "no_sample_folder" and out["ok"] is False


@pytest.mark.parametrize(
    ("change", "status"),
    [
        (lambda t: t.update({INBOX: [_folder("B기업", "b")]}), "shipper_folder_missing"),
        (lambda t: t.update({"a": []}), "docs_folder_missing"),
    ],
)
def test_missing_folders(env, monkeypatch, change, status):
    tree = _tree()
    change(tree)
    _drive(monkeypatch, tree)
    assert service.check("A")["status"] == status


def test_drive_not_connected(env, monkeypatch):
    calls = _drive(monkeypatch, _tree())
    monkeypatch.setattr(service.drive, "status", lambda: {"ok": False, "reason": "token.json 없음"})
    out = service.check("A")
    assert out["status"] == "drive_not_connected" and out["ok"] is False and calls == []


def test_drive_error(env, monkeypatch):
    def fail(folder_id, h):
        raise httpx.ConnectError("x")

    monkeypatch.setattr(service.drive, "list_children", fail)
    out = service.check("A")
    assert out["status"] == "drive_error" and out["ok"] is False


def test_search_returning_other_basis_is_not_success(env, monkeypatch):
    _drive(monkeypatch, _tree())
    monkeypatch.setattr(
        service.model_docs,
        "find_model_docs",
        lambda *a, **k: {
            "ok": True,
            "reason": "",
            "path": "A기업/x/MODEL-100",
            "basis": "record",
            "files": [{}],
        },
    )
    out = service.check("A")
    assert out["status"] == "mismatch" and out["ok"] is False


def test_search_not_found_is_not_success(env, monkeypatch):
    _drive(monkeypatch, _tree())
    monkeypatch.setattr(
        service.model_docs,
        "find_model_docs",
        lambda *a, **k: {
            "ok": False,
            "reason": "이 모델의 자료 폴더 없음",
            "path": "A기업/x/MODEL-100",
            "basis": "model",
            "files": [],
        },
    )
    out = service.check("A")
    assert out["status"] == "not_found" and out["folder_found"] is False and out["ok"] is False


def test_api(env, monkeypatch):
    from app.main import app

    _drive(monkeypatch, _tree())
    c = TestClient(app)
    r = c.post("/api/settings/shippers/A/folder-search-check")
    assert (
        r.status_code == 200
        and r.json()["status"] == "ok"
        and r.json()["returned_basis"] == "model"
    )
    _no_ids(r.json())
    assert c.post("/api/settings/shippers/NOPE/folder-search-check").status_code == 404
