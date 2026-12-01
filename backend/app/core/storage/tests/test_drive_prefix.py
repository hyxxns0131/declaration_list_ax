"""드라이브에 새로 만드는 폴더·파일 이름 앞에 '(AX 연습용) ' (HS 요청 12/01). 실제 접속 없이 가짜 httpx."""

import pytest

from app.core.storage import drive


class _Resp:
    def __init__(self, data: dict):
        self._data = data
        self.status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self) -> dict:
        return self._data


@pytest.fixture()
def fake(monkeypatch, tmp_path):
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "WRITE_ROOT")
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "INBOX")
    from app.core.config import get_settings

    get_settings.cache_clear()
    existing: dict[tuple[str, str], str] = {}  # (parent, name) → id
    created: list[dict] = []

    def get(url, params=None, headers=None, timeout=None):
        q = (params or {}).get("q", "")
        name = (
            q.split("name = '")[1].split("' and")[0].replace("\\'", "'") if "name = '" in q else ""
        )
        parent = q.split("and '")[1].split("' in parents")[0] if "' in parents" in q else ""
        fid = existing.get((parent, name))
        return _Resp({"files": [{"id": fid}] if fid else []})

    def post(url, params=None, json=None, files=None, headers=None, timeout=None):
        if json is not None:  # 폴더 만들기
            fid = f"id{len(created)}"
            created.append({"kind": "folder", "name": json["name"], "parent": json["parents"][0]})
            existing[(json["parents"][0], json["name"])] = fid
            return _Resp({"id": fid})
        import json as _j

        meta = _j.loads(files["metadata"][1])
        created.append({"kind": "file", "name": meta["name"], "parent": meta["parents"][0]})
        return _Resp({"id": "file1"})

    monkeypatch.setattr(drive.httpx, "get", get)
    monkeypatch.setattr(drive.httpx, "post", post)
    monkeypatch.setattr(drive.google_auth, "headers", lambda: {"Authorization": "x"})
    monkeypatch.setattr(drive.google_auth, "configured", lambda: True)
    yield existing, created
    get_settings.cache_clear()


def test_practice_name_adds_prefix_once():
    assert drive.practice_name("처리완료") == "(AX 연습용) 처리완료"
    assert drive.practice_name("(AX 연습용) 처리완료") == "(AX 연습용) 처리완료"


def test_new_folders_and_files_get_prefix(fake, tmp_path):
    _, created = fake
    f = tmp_path / "CI.xlsx"
    f.write_bytes(b"x")
    out = drive.upload(f, "doc1_CI.xlsx", ["A", "VBL001 M1 외"])
    assert out["ok"]
    assert [c["name"] for c in created] == [
        "(AX 연습용) A",
        "(AX 연습용) VBL001 M1 외",
        "(AX 연습용) doc1_CI.xlsx",
    ]


def test_existing_unprefixed_folder_is_reused_not_duplicated(fake, tmp_path):
    existing, created = fake
    existing[("WRITE_ROOT", "A")] = "OLD_A"  # 예전에 접두어 없이 만든 폴더
    assert drive.folder_path(["A"]) == "OLD_A"
    assert created == []  # 새로 만들지 않고, 이름도 바꾸지 않음
