"""12/10 자료 폴더 구조: 연결된 화주 폴더에서 가져오고, 새 정밀실적 폴더 이름도 번호·날짜를 읽는다(실제 드라이브 안 씀)."""

import pytest

from app.a2_registry.drive_import import service as di
from app.a4_settings.drive_folders import service as folders
from app.core.storage import drive


@pytest.mark.parametrize(
    "name",
    [
        "정밀실적 202600000001 (2026-12-01)",  # 새로 만드는 이름
        "정밀 실적 202600000001 (2026-12-01)",  # 실제 A사 대부분
        "정밀실적 202600000001(2026-12-01)",
    ],
)
def test_record_folder_names(name):
    assert di.record_folder(name) == ("202600000001", "2026-12-01")


def _kids():
    f = drive.FOLDER_MIME
    return [
        {"id": "s", "name": "C사", "mimeType": f},
        {"id": "k", "name": "C기업", "mimeType": f},
    ]


def test_linked_folder_wins(monkeypatch):
    monkeypatch.setattr(drive, "list_children", lambda fid, h: _kids())
    monkeypatch.setattr(folders, "pick_folder", lambda sid, kids: (folders.CONNECTED, "C기업", "k"))
    got, why = di._shipper_folder("C1", "root", {})
    assert got["id"] == "k" and why == ""


def test_ambiguous_not_chosen(monkeypatch):
    monkeypatch.setattr(drive, "list_children", lambda fid, h: _kids())
    monkeypatch.setattr(folders, "pick_folder", lambda sid, kids: (folders.AMBIGUOUS, "C사"))
    got, why = di._shipper_folder("C1", "root", {})
    assert got is None and "고르지 않음" in why
