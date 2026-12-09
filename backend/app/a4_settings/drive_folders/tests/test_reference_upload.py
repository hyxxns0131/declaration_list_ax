import hashlib
from datetime import date
from json import dumps, loads
from types import SimpleNamespace

import httpx
import pytest

from app.a3_judge.model_docs import service as search
from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.folder_search_check import service as check
from app.core.errors import AppError
from app.core.storage import drive

REC = "202600000001"
DECL = f"{REC} 수입신고서.json"
REPORT = f"{REC} 시험성적서.json"
DAY = date(2026, 12, 1)


@pytest.fixture
def local_drive(monkeypatch):
    state = SimpleNamespace(basis="model", posts=0, fail_first_copy=False, tree={"c": []})
    monkeypatch.setattr(refs, "folder_search_basis", lambda sid: state.basis)
    monkeypatch.setattr(refs.folders, "_headers", dict)
    monkeypatch.setattr(refs.folders, "write_target", lambda sid, headers: ("c", "C사"))
    state.tree["inbox"] = [{"id": "c", "name": "C사", "mimeType": drive.FOLDER_MIME}]
    monkeypatch.setattr(drive, "list_children", lambda parent, headers: state.tree[parent])
    monkeypatch.setattr(drive, "status", lambda: {"ok": True})
    monkeypatch.setattr(search.google_auth, "headers", lambda: {"Authorization": "mock"})
    monkeypatch.setattr(
        search, "get_settings", lambda: SimpleNamespace(drive_inbox_folder_id="inbox")
    )
    monkeypatch.setattr(search, "search_order", lambda sid: (state.basis,))
    monkeypatch.setattr(check, "get_settings", search.get_settings)
    monkeypatch.setattr(check, "folder_search_basis", lambda sid: state.basis)
    connected = (refs.folders.CONNECTED, "C사", "c")
    monkeypatch.setattr(refs.folders, "pick_folder", lambda *args: connected)
    monkeypatch.setattr(refs.folders, "resolve", lambda *args: connected)

    def get(method, url, *, params, **kwargs):
        parent = params["q"].split("'")[1]
        return httpx.Response(
            200, json={"files": state.tree[parent]}, request=httpx.Request(method, url)
        )

    def post(url, *, json=None, files=None, **kwargs):
        state.posts += 1
        fid = str(state.posts)
        if json:
            state.tree[fid] = []
            parent = json["parents"][0]
            item = {"id": fid, "name": json["name"], "mimeType": json["mimeType"]}
        else:
            meta = loads(files["metadata"][1])
            parent = meta["parents"][0]
            item = {
                "id": fid,
                "name": meta["name"],
                "mimeType": files["file"][2],
                "sha256Checksum": hashlib.sha256(files["file"][1]).hexdigest(),
            }
        state.tree[parent].append(item)
        if files and state.fail_first_copy:
            state.fail_first_copy = False
            raise httpx.ReadTimeout("response lost")
        return httpx.Response(200, request=httpx.Request("POST", url))

    monkeypatch.setattr(drive, "google_request", get)
    monkeypatch.setattr(httpx, "post", post)
    return state


@pytest.mark.parametrize(
    ("basis", "names", "model", "approved", "suffixes"),
    [
        (
            "model",
            [DECL, "M-01.xlsx", REPORT],
            "M-01",
            DAY,
            [f"M-01/{DECL}", "M-01/M-01.xlsx", f"M-01/정밀실적 {REC} (2026-12-01)/{REPORT}"],
        ),
        (
            "record",
            [DECL, REPORT, "TEST PRODUCT.png"],
            "",
            None,
            [f"{REC}/{DECL}", f"{REC}/{REPORT}", f"{REC}/TEST PRODUCT.png"],
        ),
    ],
)
def test_c_uses_either_saved_basis(local_drive, basis, names, model, approved, suffixes):
    local_drive.basis = basis
    args = ("C-test", names, model, REC, approved)
    payloads = [
        dumps({"receipt_no": REC}).encode() if name.endswith(".json") else b"TEST" for name in names
    ]
    plan = refs.place(*args)
    assert plan["paths"] == [f"C사/{refs.MODEL_DOCS_DIR}/{suffix}" for suffix in suffixes]
    assert local_drive.posts == 0
    assert refs.place(*args, key=plan["key"], payloads=payloads)["saved"] == 3
    assert refs.place(*args, key=plan["key"], payloads=payloads)["already"] == 3
    before = local_drive.posts
    assert check.check("C-test")["ok"]
    found = search.find_model_docs("C-test", model, REC)
    expected = (
        {"precise", "import_decl", "excel", "test_report"}
        if basis == "model"
        else {"import_decl", "test_report", "image"}
    )
    assert {f["kind"] for f in found["files"]} == expected
    assert local_drive.posts == before


def test_retry_after_lost_response_and_no_overwrite(local_drive):
    local_drive.fail_first_copy = True
    args = ("C-test", ["M-01.xlsx", DECL], "M-01", REC, None)
    plan = refs.place(*args)
    with pytest.raises(AppError, match="저장을 확인하지 못했습니다"):
        refs.place(*args, key=plan["key"], payloads=[b"TEST", b"{}"])
    saved = refs.place(*args, key=plan["key"], payloads=[b"TEST", b"{}"])
    assert (saved["saved"], saved["already"]) == (1, 1)
    before = local_drive.posts
    with pytest.raises(AppError, match="같은 이름의 다른 파일"):
        refs.place(*args, key=plan["key"], payloads=[b"different", b"{}"])
    assert local_drive.posts == before


def test_missing_date_and_mixed_models_stop_without_writing(local_drive):
    with pytest.raises(AppError, match="실적 날짜"):
        refs.place("C-test", [REPORT], "M-01", REC, None)
    args = ("C-test", [REPORT], "M-01", REC, DAY)
    plan = refs.place(*args)
    with pytest.raises(AppError, match="모델 연결"):
        refs.place(*args, key=plan["key"], payloads=[b'{"models":["M-01","M-02"]}'])
    assert local_drive.posts == 0
