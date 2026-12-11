"""[서류 다운로드 받기](12/11) — 모의 목록·모의 드라이브(실제 드라이브 없음). 가상 이름만.

KHS 목록(drive_shipments)에 있는 이 화주 선적서류 파일만 받는다. 1개는 그대로, 여러 개는 ZIP(폴더 경로 보존·같은 이름
덮어쓰지 않음). 목록 밖 파일(다른 화주·처리완료)·선적서류 없음·드라이브 오류는 받지 않고 이유. 행·가져옴 기록·이동 없음."""

import io
import zipfile

import httpx
import pytest

from app.a4_settings.drive_folders import intake_download as dl
from app.core.errors import AppError

PREFIX = "A기업 › 선적서류"
SHIPS = [
    {"key": "F1", "label": f"{PREFIX} › 건-0001", "files": [
        {"ref": "f1a", "name": "CI.xlsx"}, {"ref": "f1b", "name": "BL.pdf"}]},
    {"key": "F2", "label": f"{PREFIX} › 묶음 / 건-0002", "files": [
        {"ref": "f2a", "name": "CI.xlsx"}, {"ref": "f2b", "name": "CI.xlsx"}]},
    # KHS 목록이 공유 폴더 훑기로 돌려준 다른 곳의 폴더(이 화주 선적서류 아님) → 받지 않는다
    {"key": "X1", "label": "선적서류 공유 › B기업 / 1", "files": [{"ref": "x1a", "name": "CI.xlsx"}]},
]  # fmt: skip
BODY = {"f1a": b"ci-1", "f1b": b"bl-1", "f2a": b"ci-2a", "f2b": b"ci-2b", "x1a": b"other"}


@pytest.fixture
def env(monkeypatch, tmp_path):
    calls: dict[str, list] = {"download": [], "writes": []}
    monkeypatch.setattr(dl, "_hold_dir", lambda: tmp_path)
    monkeypatch.setattr(
        dl.sources,
        "shipper_shipping_root",
        lambda sid: ("shipper", PREFIX, "SD") if sid == "A" else None,
    )
    monkeypatch.setattr(
        dl.sources,
        "drive_shipments",
        lambda sid, d="", a=False: {"ok": True, "reason": "", "shipments": SHIPS},
    )
    monkeypatch.setattr(
        dl.sources, "drive_import", lambda *a, **k: calls["writes"].append("import")
    )
    monkeypatch.setattr(
        dl.drive, "move_file", lambda *a, **k: calls["writes"].append("move"), raising=False
    )

    def files_in(key):
        ship = next(s for s in SHIPS if s["key"] == key)
        return [{"id": f["ref"], "name": f["name"], "mimeType": "x"} for f in ship["files"]]

    def download_doc(f):
        calls["download"].append(f["id"])
        return f["name"], BODY[f["id"]]

    monkeypatch.setattr(dl.drive, "files_in", files_in)
    monkeypatch.setattr(dl.drive, "download_doc", download_doc)
    monkeypatch.setattr(dl.masking, "screen_names", lambda: ["실명화주"])
    monkeypatch.setattr(dl.local_db, "audit", lambda *a, **k: None)
    return calls


def test_one_file_is_returned_as_is(env):
    out = dl.prepare("A", [{"key": "F1", "ref": "f1b"}])
    assert (out["files_ok"], out["failed"], out["filename"]) == (1, [], "BL.pdf")
    assert dl.take("A", out["file_id"]) == ("BL.pdf", b"bl-1")
    assert env["download"] == ["f1b"]  # 체크한 것만


def test_many_files_zip_keeps_paths_and_same_names(env):
    picks = [{"key": "F1", "ref": "f1a"}, {"key": "F2", "ref": "f2a"}, {"key": "F2", "ref": "f2b"}]
    out = dl.prepare("A", picks)
    assert out["files_ok"] == 3 and out["filename"].endswith(".zip")
    name, data = dl.take("A", out["file_id"])
    z = zipfile.ZipFile(io.BytesIO(data))
    assert sorted(z.namelist()) == [
        "건-0001/CI.xlsx",
        "묶음/건-0002/CI (2).xlsx",
        "묶음/건-0002/CI.xlsx",
    ]
    assert z.read("건-0001/CI.xlsx") == b"ci-1"
    assert {z.read("묶음/건-0002/CI.xlsx"), z.read("묶음/건-0002/CI (2).xlsx")} == {
        b"ci-2a",
        b"ci-2b",
    }
    assert sorted(env["download"]) == ["f1a", "f2a", "f2b"]


def test_read_only_no_import_no_move(env):
    dl.prepare("A", [{"key": "F1", "ref": "f1a"}, {"key": "F1", "ref": "f1b"}])
    assert env["writes"] == []


def test_outside_own_shipping_folder_refused(env):
    out = dl.prepare(
        "A", [{"key": "X1", "ref": "x1a"}, {"key": "F1", "ref": "zzz"}, {"key": "F1", "ref": "f1a"}]
    )
    assert out["files_ok"] == 1 and len(out["failed"]) == 2
    assert all("목록에 없어" in f["reason"] for f in out["failed"])
    assert "x1a" not in env["download"]


def test_no_shipping_folder_is_not_ready(env):
    with pytest.raises(AppError) as e:
        dl.prepare("B", [{"key": "F1", "ref": "f1a"}])
    assert e.value.code == "not_ready" and env["download"] == []


def test_drive_errors_listed_with_reason(env, monkeypatch):
    def broken(f):
        raise httpx.HTTPStatusError(
            "x", request=httpx.Request("GET", "u"), response=httpx.Response(403)
        )

    monkeypatch.setattr(dl.drive, "download_doc", broken)
    out = dl.prepare("A", [{"key": "F1", "ref": "f1a"}])
    assert out["file_id"] == "" and out["failed"][0]["reason"].startswith("권한 없음")


def test_drive_off_and_empty_pick(env, monkeypatch):
    with pytest.raises(AppError):
        dl.prepare("A", [])
    monkeypatch.setattr(
        dl.sources,
        "drive_shipments",
        lambda *a, **k: {"ok": False, "reason": "드라이브 미연결: x", "shipments": []},
    )
    with pytest.raises(AppError) as e:
        dl.prepare("A", [{"key": "F1", "ref": "f1a"}])
    assert e.value.code == "drive_off"


def test_take_once_and_only_same_shipper(env):
    out = dl.prepare("A", [{"key": "F1", "ref": "f1a"}])
    with pytest.raises(AppError):
        dl.take("B", out["file_id"])
    dl.take("A", out["file_id"])
    with pytest.raises(AppError):
        dl.take("A", out["file_id"])  # 한 번 받으면 지움
    with pytest.raises(AppError):
        dl.take("A", "../../etc")


def test_zip_paths_sanitize():
    assert dl.zip_paths([(["..", "a:b"], "x/y.pdf"), (["..", "a:b"], "X/Y.PDF")]) == [
        "_/a_b/x_y.pdf",
        "_/a_b/X_Y (2).PDF",
    ]
