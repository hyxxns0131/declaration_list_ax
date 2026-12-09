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
    """A사: 모델번호 폴더 2개(MODEL-100에 파일 2, MODEL-200 빈), B사: 실적번호 폴더(REC_1 빈, REC_2 파일 1).
    다른 화주 폴더(C사)는 열면 안 된다."""
    return {
        INBOX: [_folder("A사", "a"), _folder("B사", "b"), _folder("C사", "c")],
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
        (lambda t: t.update({INBOX: [_folder("B사", "b")]}), "shipper_folder_missing"),
        (lambda t: t.update({"a": []}), "docs_folder_missing"),
    ],
)
def test_missing_folders(env, monkeypatch, change, status):
    tree = _tree()
    change(tree)
    _drive(monkeypatch, tree)
    assert service.check("A")["status"] == status


def test_no_token_needs_login(env, monkeypatch):
    calls = _drive(monkeypatch, _tree())
    monkeypatch.setattr(service.drive, "status", lambda: {"ok": False, "reason": "token.json 없음"})
    out = service.check("A")
    assert out["status"] == "login_required" and out["ok"] is False and calls == []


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
            "path": "A사/x/MODEL-100",
            "folder_url": "https://drive.google.com/drive/folders/a-m1",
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
            "path": "A사/x/MODEL-100",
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


# ---- 12/09: 실패 이유 구분 · 연결 폴더 기준(drive_folders.resolve 공용) ----
from app.a4_settings.drive_folders import store  # noqa: E402

URL = "https://drive.google.com/drive/folders/{}"


def _link(sid, fid, label):
    data = store.load()
    data["folders"][sid] = {"folder_id": fid, "label": label, "saved_at": "2026-12-09T00:00:00"}
    store.save(data)


def _linked(sid):
    e = store.load()["folders"].get(sid) or {}
    return e.get("folder_id"), e.get("label")


def _status_error(code):
    def fail(folder_id, h):
        req = httpx.Request("GET", "https://example.invalid/drive")
        raise httpx.HTTPStatusError("x", request=req, response=httpx.Response(code, request=req))

    return fail


def _a_named(name, fid="a2"):
    """A 화주 폴더 이름만 바꾼 나무(A사 자리에 name)."""
    tree = _tree()
    tree[INBOX] = [_folder(name, fid), _folder("B사", "b")]
    tree[fid] = [_folder(DOCS, f"{fid}-docs")]
    tree[f"{fid}-docs"] = [_folder("MODEL-100", f"{fid}-m1")]
    tree[f"{fid}-m1"] = [_file("라벨.pdf", f"{fid}-f1")]
    return tree


def _fake_search_in(folder_ids: dict[str, str]):
    """연결 폴더를 쓰는 검색 함수 흉내(LSY 패치 뒤 동작): 화주 → 그 폴더의 MODEL-100 폴더 주소."""

    def find(shipper_id, model, record_no="", name_en="", fresh=False):
        fid = folder_ids[shipper_id]
        return {
            "ok": True,
            "reason": "",
            "path": f"x/{DOCS}/{model}",
            "basis": "model",
            "folder_url": URL.format(f"{fid}-m1"),
            "files": [{"id": "f"}],
        }

    return find


@pytest.mark.parametrize("name", ["A사", "A기업", "A"])
def test_unlinked_connects_each_name_and_checks_that_folder(env, monkeypatch, name):
    """연결이 없으면 A사 → A기업 → A로 찾아 연결·저장하고, 그 폴더 안에서 고른 폴더로 확인한다."""
    _drive(monkeypatch, _a_named(name))
    monkeypatch.setattr(service.model_docs, "find_model_docs", _fake_search_in({"A": "a2"}))
    out = service.check("A")
    assert out["status"] == "ok" and out["label"] == name and out["file_count"] == 1
    assert _linked("A") == ("a2", name)  # [다시 불러오기]와 같은 연결 저장
    _no_ids(out)


def test_linked_folder_wins_over_separate_a_sa_folder(env, monkeypatch):
    """A기업에 연결돼 있으면 A사 폴더가 따로 있어도 A기업 폴더로 확인한다(옮겨 가지 않음)."""
    tree = _a_named("A기업", "a2")
    tree[INBOX].append(_folder("A사", "a"))
    _drive(monkeypatch, tree)
    _link("A", "a2", "A기업")
    monkeypatch.setattr(service.model_docs, "find_model_docs", _fake_search_in({"A": "a2"}))
    out = service.check("A")
    assert out["status"] == "ok" and out["label"] == "A기업"
    assert _linked("A") == ("a2", "A기업")


def _name_only_search(tree):
    """'A사' 이름 폴더만 보는 검색 함수 흉내(연결 폴더를 쓰지 않는 검색) — 검색 확인이 불일치를 알아채는지."""

    def find(shipper_id, model, record_no="", name_en="", fresh=False):
        top = next((k for k in tree[INBOX] if k["name"] == "A사"), None)
        if not top:
            return {
                "ok": False,
                "reason": "화주 폴더 없음(A사)",
                "path": "",
                "basis": "model",
                "files": [],
            }
        return {
            "ok": True,
            "reason": "",
            "path": f"A사/{DOCS}/{model}",
            "basis": "model",
            "folder_url": URL.format("a-m1"),
            "files": [{"id": "f"}],
        }

    return find


def test_search_looking_at_other_folder_is_reported(env, monkeypatch):
    """연결은 A기업인데 검색 함수가 A사 폴더를 보면 성공으로 보이지 않고 search_folder_differs."""
    tree = _a_named("A기업", "a2")
    tree[INBOX].append(_folder("A사", "a"))
    _drive(monkeypatch, tree)
    _link("A", "a2", "A기업")
    monkeypatch.setattr(service.model_docs, "find_model_docs", _name_only_search(tree))
    out = service.check("A")
    assert out["status"] == "search_folder_differs" and out["ok"] is False
    assert out["folder_found"] is False and out["file_count"] == 0


def test_search_not_finding_shipper_folder_is_reported(env, monkeypatch):
    tree = _a_named("A기업")  # A사 폴더는 없음
    _drive(monkeypatch, tree)
    monkeypatch.setattr(service.model_docs, "find_model_docs", _name_only_search(tree))
    out = service.check("A")
    assert out["status"] == "search_folder_differs" and out["label"] == "A기업"


def test_duplicate_names_are_not_picked(env, monkeypatch):
    tree = _tree()
    tree[INBOX] = [_folder("A사", "a"), _folder("A사", "a9"), _folder("A기업", "a2")]
    _drive(monkeypatch, tree)
    out = service.check("A")
    assert out["status"] == "shipper_folder_ambiguous" and out["label"] == "A사"
    assert _linked("A") == (None, None)  # 고르지 않고 저장도 안 함
    _no_ids(out)


def test_missing_shipper_folder_lists_candidates(env, monkeypatch):
    tree = _tree()
    tree[INBOX] = [_folder("B사", "b")]
    _drive(monkeypatch, tree)
    out = service.check("A")
    assert out["status"] == "shipper_folder_missing" and out["candidates"] == "A사·A기업·A"


@pytest.mark.parametrize(
    ("code", "status"), [(401, "login_required"), (403, "permission_denied"), (500, "drive_error")]
)
def test_http_status_decides_reason(env, monkeypatch, code, status):
    monkeypatch.setattr(service.drive, "list_children", _status_error(code))
    out = service.check("A")
    assert out["status"] == status and out["ok"] is False
    _no_ids(out)


def test_permission_error_inside_linked_folder(env, monkeypatch):
    tree = _tree()
    real = _drive(monkeypatch, tree)  # noqa: F841
    base = service.drive.list_children

    def partly(folder_id, h):
        if folder_id == "a":
            return _status_error(403)(folder_id, h)
        return base(folder_id, h)

    monkeypatch.setattr(service.drive, "list_children", partly)
    out = service.check("A")
    assert out["status"] == "permission_denied" and out["label"] == "A사"


def test_token_refresh_failure_needs_login(env, monkeypatch):
    calls = _drive(monkeypatch, _tree())
    monkeypatch.setattr(service.google_auth, "headers", lambda: None)
    assert service.check("A")["status"] == "login_required" and calls == []


def test_inbox_not_configured(env, monkeypatch):
    from types import SimpleNamespace

    calls = _drive(monkeypatch, _tree())
    monkeypatch.setattr(service, "get_settings", lambda: SimpleNamespace(drive_inbox_folder_id=""))
    assert service.check("A")["status"] == "folder_not_configured" and calls == []


def test_saved_link_permission_check_keeps_link(env, monkeypatch):
    """저장된 폴더가 목록에 없고 그 폴더 확인이 403이면 권한 없음 — 연결은 지우지 않는다."""
    _drive(monkeypatch, _tree())
    _link("A", "gone", "A사")

    class R:
        status_code = 403

    monkeypatch.setattr(service.drive_folders.drive, "google_request", lambda *a, **k: R())
    out = service.check("A")
    assert out["status"] == "permission_denied" and _linked("A") == ("gone", "A사")


# ---- 실제 검색 함수(a3 model_docs, 12/09 연결 폴더 기준)와 함께: 가짜는 드라이브 목록뿐 ----
@pytest.mark.parametrize("name", ["A사", "A기업", "A"])
def test_real_search_each_compatible_name(env, monkeypatch, name):
    _drive(monkeypatch, _a_named(name))
    out = service.check("A")
    assert out["status"] == "ok" and out["label"] == name and out["file_count"] == 1
    _no_ids(out)


def test_real_search_uses_linked_folder_not_separate_a_sa(env, monkeypatch):
    tree = _a_named("A기업", "a2")
    tree[INBOX].append(_folder("A사", "a"))
    _drive(monkeypatch, tree)
    _link("A", "a2", "A기업")
    out = service.check("A")
    assert out["status"] == "ok" and out["label"] == "A기업" and _linked("A") == ("a2", "A기업")
