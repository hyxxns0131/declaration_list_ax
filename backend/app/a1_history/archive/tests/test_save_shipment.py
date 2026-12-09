"""서류 올리기 원본 → 연결 화주 폴더 바로 아래 선적 건 폴더(12/10). 가짜 드라이브만(실제 드라이브·토큰 안 씀).

올리기 → 처리완료 이동까지 한 흐름, 재업로드 중복 없음, 이미 처리완료에 있으면 새로 만들지 않음, 실패하면 다른 곳에 두지 않음."""

import json

import httpx
import pytest

from app.a1_history.archive import service as archive
from app.a1_history.archive.tests.test_archive_move import (  # noqa: F401 — env 고정물 재사용
    FOLDER,
    LABEL,
    ROOT,
    FakeDrive,
    H,
    _f,
)
from app.core.errors import AppError
from app.core.storage import drive


class UploadDrive(FakeDrive):
    """FakeDrive + 파일 올리기(files=)."""

    def __init__(self, monkeypatch, tree):
        super().__init__(monkeypatch, tree)
        # 연결 폴더 판정(write_target)은 drive_folders 시험에서 본다. 여기선 'C기업'에 연결된 신규 화주로 고정
        monkeypatch.setattr(archive.drive_folders, "write_target", lambda *a, **k: ("c", "C기업"))
        self.uploads: list[tuple[str, str]] = []
        self.fail_upload = None

    def request(self, method, url, **kw):
        if method == "POST" and "files" in kw:
            if self.fail_upload:
                return httpx.Response(self.fail_upload, json={}, request=httpx.Request("POST", url))
            meta = json.loads(kw["files"]["metadata"][1])
            parent = meta["parents"][0]
            fid = f"file-{len(self.uploads)}"
            self.uploads.append((parent, meta["name"]))
            self.tree.setdefault(parent, []).append(
                {"id": fid, "name": meta["name"], "mimeType": "application/pdf"}
            )
            return httpx.Response(200, json={"id": fid}, request=httpx.Request("POST", url))
        return super().request(method, url, **kw)


def _tree():
    return {
        ROOT: [_f("C기업", "c"), _f("A사", "a")],
        "c": [
            _f("결과물", "c-res"),
            _f("처리완료", "c-done"),
            _f("현품사진 및 한글표시 사항", "c-docs"),
        ],
        "c-done": [],
    }


@pytest.fixture()
def files(tmp_path):
    out = []
    for n in ("ci.xlsx", "bl.pdf"):
        p = tmp_path / n
        p.write_bytes(b"TEST")
        out.append((p, f"d_{n}"))
    return out


@pytest.mark.usefixtures("env")
def test_upload_goes_directly_under_linked_folder_then_archive(monkeypatch, files):
    fake = UploadDrive(monkeypatch, _tree())
    out = archive.save_shipment("C1", LABEL, files, H)
    assert out["ok"] and out["place"] == "linked" and out["saved"] == 2
    ship = next(c for c in fake.tree["c"] if c["name"] == f"(AX 연습용) {LABEL}")
    assert fake.names(ship["id"]) == ["(AX 연습용) d_bl.pdf", "(AX 연습용) d_ci.xlsx"]
    assert "C사" not in {c["name"] for c in fake.tree[ROOT]}  # 따로 'C사' 폴더를 만들지 않음
    # 같은 서류 다시 올리기 → 파일·폴더 중복 없음
    again = archive.save_shipment("C1", LABEL, files, H)
    assert (again["saved"], again["already"]) == (0, 2) and len(fake.uploads) == 2
    # 처리완료 이동: 연결 폴더 바로 아래에서 찾아 옮김, 재시도는 already
    assert archive.move_done("C1", LABEL, H)["status"] == "moved"
    assert fake.names("c-done") == [f"(AX 연습용) {LABEL}"]
    assert archive.move_done("C1", LABEL, H)["status"] == "already"
    # 처리완료 뒤 같은 건 재업로드 → 새 폴더를 만들지 않고 처리완료 안 폴더에(이동 conflict 방지)
    late = archive.save_shipment("C1", LABEL, files, H)
    assert late["place"] == "done" and late["already"] == 2
    assert not any(c["name"] == f"(AX 연습용) {LABEL}" for c in fake.tree["c"])


@pytest.mark.usefixtures("env")
def test_upload_failure_keeps_nothing_elsewhere_and_retry_finishes(monkeypatch, files):
    fake = UploadDrive(monkeypatch, _tree())
    fake.fail_upload = 403
    out = archive.save_shipment("C1", LABEL, files, H)
    assert not out["ok"] and out["reason"] == "drive_permission_denied"
    fake.fail_upload = None
    out = archive.save_shipment("C1", LABEL, files, H)
    assert out["ok"] and out["saved"] == 2
    folders = [c for c in fake.tree["c"] if c["mimeType"] == FOLDER and LABEL in c["name"]]
    assert len(folders) == 1  # 재시도해도 선적 건 폴더 하나


@pytest.mark.usefixtures("env")
def test_two_same_name_shipments_not_chosen(monkeypatch, files):
    tree = _tree()
    tree["c"] += [_f(f"(AX 연습용) {LABEL}", "s1")]
    tree["c-done"] = [_f(LABEL, "s2")]
    fake = UploadDrive(monkeypatch, tree)
    out = archive.save_shipment("C1", LABEL, files, H)
    assert out["reason"] == "ambiguous" and fake.uploads == [] and fake.posts == []


@pytest.mark.parametrize("code", ["shipper_folder_missing", "shipper_folder_ambiguous"])
@pytest.mark.usefixtures("env")
def test_folder_problems_do_not_upload_elsewhere(monkeypatch, files, code):
    fake = UploadDrive(monkeypatch, _tree())

    def boom(*a, **k):
        raise AppError(code, "x", 409)

    monkeypatch.setattr(archive.drive_folders, "write_target", boom)
    out = archive.save_shipment("C1", LABEL, files, H)
    assert out == {**out, "ok": False, "legacy": False, "reason": code}
    assert fake.uploads == [] and fake.posts == []


@pytest.mark.usefixtures("env")
def test_read_only_inbox_tells_caller_to_use_old_place(monkeypatch, files):
    def ro(*a, **k):
        raise AppError("read_only_drive", "x", 409)

    monkeypatch.setattr(archive.drive_folders, "write_target", ro)
    monkeypatch.setattr(drive, "google_request", lambda *a, **k: pytest.fail("요청 금지"))
    assert archive.save_shipment("C1", LABEL, files, H)["legacy"] is True
