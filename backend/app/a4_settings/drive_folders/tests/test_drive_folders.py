"""드라이브 접수 폴더 목록·화주별 폴더 연결.

- 가명만 돌려주고, 공용·미확인·다른 화주 폴더는 고를 수 없다. 각 화주는 자기 가명 폴더만 연결한다.
- 폴더 ID는 DATA_DIR 파일에만 저장하고, 정상·오류(422 포함) 응답 어디에도 나오지 않는다.
- 실제 드라이브는 부르지 않는다: google_auth.headers·drive.list_children을 가짜로 바꾸고,
  드라이브를 바꾸는 함수(폴더 만들기·옮기기·올리기·가져오기)는 불리면 실패하게 막는다.
  token.json도 임시 경로(없는 파일)로 돌려 실제 토큰을 읽거나 갱신하지 않는다.
"""

import json
import shutil

import httpx
import pytest
from fastapi.testclient import TestClient

from app.a4_settings.drive_folders import service, store
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import service as shippers
from app.core.errors import AppError

FOLDER = service.drive.FOLDER_MIME
SECRET_NAME = "비공개폴더이름"  # 허용 목록 밖 이름: 응답 어디에도 나오면 안 된다
SECRET_ID = "SECRET-FOLDER-ID-A"  # 가짜 폴더 ID: 저장 파일에만 있고 응답에는 없어야 한다
INBOX_ID = "test-inbox-id"
SECRETS = (SECRET_NAME, SECRET_ID, "SECRET-FOLDER-ID", INBOX_ID)


@pytest.fixture()
def rules(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", INBOX_ID)
    # 실제 token.json 안 씀
    monkeypatch.setenv("GOOGLE_TOKEN_FILE", str(tmp_path / "no-token.json"))
    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    d = tmp_path / "rules"
    (d / "shippers").mkdir(parents=True)
    for name in ("catalog.json", "default.json", "customs_code.json"):
        shutil.copy(RULES_DIR / name, d / name)
    for sid in ("A", "B"):
        (d / "shippers" / f"{sid}.json").write_text(
            json.dumps({"shipper_id": sid, "display_name": f"{sid}사"}), encoding="utf-8"
        )
    _forbid_drive_writes(monkeypatch)
    yield d
    get_settings.cache_clear()


def _forbid_drive_writes(monkeypatch):
    """드라이브를 바꾸거나 내려받는 함수는 불리면 바로 실패한다."""

    def boom(*a, **kw):
        raise AssertionError("드라이브 변경·다운로드 함수가 불렸습니다")

    for name in ("folder_path", "_find_or_create", "move_folder", "upload", "inbox_folders"):
        monkeypatch.setattr(service.drive, name, boom)


def _drive(monkeypatch, names, files=(), ids=None):
    """가짜 드라이브: 접수 폴더 바로 아래 항목. ids로 이름별 가짜 폴더 ID를 줄 수 있다."""
    ids = ids or {}
    calls = []

    def fake_list(folder_id, h):
        calls.append(folder_id)
        return [{"id": ids.get(n, f"id-{n}"), "name": n, "mimeType": FOLDER} for n in names] + [
            {"id": f"id-{n}", "name": n, "mimeType": "application/pdf"} for n in files
        ]

    monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})
    monkeypatch.setattr(service.drive, "list_children", fake_list)
    return calls


def _no_secret(text: str) -> None:
    for s in SECRETS:
        assert s not in text


def _err(fn, *a, **kw) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*a, **kw)
    _no_secret(e.value.message)
    return e.value


# --- 목록 (기존) ---
def test_classify_pseudonym_system_unknown():
    out = service.classify(["확인 필요", SECRET_NAME, "B기업", "처리완료", "A기업"], {"A", "B"})
    assert out == [
        {"label": "A기업", "kind": "shipper", "selectable": True},
        {"label": "B기업", "kind": "shipper", "selectable": True},
        {"label": "처리완료", "kind": "system", "selectable": False},
        {"label": "확인 필요", "kind": "system", "selectable": False},
        {"label": None, "kind": "unknown", "selectable": False, "index": 1},
    ]


def test_unregistered_shipper_folder_is_masked():
    out = service.classify(["C기업"], {"A", "B"})
    assert out == [{"label": None, "kind": "unknown", "selectable": False, "index": 1}]


def test_list_folders_hides_raw_names_ids_and_files(rules, monkeypatch):
    calls = _drive(monkeypatch, ["A기업", "B기업", "처리완료", SECRET_NAME], files=["서류.pdf"])
    out = service.list_folders(rules)
    body = json.dumps(out, ensure_ascii=False)
    assert SECRET_NAME not in body and "id-" not in body and "서류.pdf" not in body
    assert INBOX_ID not in body
    assert [f["label"] for f in out["folders"] if f["selectable"]] == ["A기업", "B기업"]
    assert calls == [INBOX_ID]  # 접수 폴더 한 번만, 하위 폴더 안으로 들어가지 않는다


def test_new_shipper_alias_becomes_selectable(rules, monkeypatch):
    shippers.create_shipper("TEST000000003", "Z", rules)
    _drive(monkeypatch, ["Z기업"])
    assert service.list_folders(rules)["folders"] == [
        {"label": "Z기업", "kind": "shipper", "selectable": True}
    ]


def test_deleted_shipper_folder_is_masked(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "Z", rules)["settings"]["shipper_id"]
    shippers.delete_shipper(sid, rules)
    _drive(monkeypatch, ["Z기업"])
    assert service.list_folders(rules)["folders"][0]["label"] is None


def test_not_configured(rules, monkeypatch):
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "")
    from app.core.config import get_settings

    get_settings.cache_clear()
    assert _err(service.list_folders, rules).code == "folder_not_configured"


def test_login_required(rules, monkeypatch):
    monkeypatch.setattr(service.google_auth, "headers", lambda: None)
    e = _err(service.list_folders, rules)
    assert (e.status, e.code) == (409, "google_login_required")


def test_drive_error(rules, monkeypatch):
    _drive(monkeypatch, [])

    def boom(folder_id, h):
        raise httpx.ConnectError("x")

    monkeypatch.setattr(service.drive, "list_children", boom)
    e = _err(service.list_folders, rules)
    assert (e.status, e.code) == (502, "google_error")


def test_list_folders_own_only_for_shipper(rules, monkeypatch):
    _drive(monkeypatch, ["A기업", "B기업", "처리완료"])
    out = service.list_folders(rules, shipper_id="A")["folders"]
    assert [(f["label"], f["selectable"]) for f in out] == [
        ("A기업", True),
        ("B기업", False),  # 다른 화주 가명: 보이되 고를 수 없음
        ("처리완료", False),
    ]


# --- 연결 ---
def test_select_own_folder_saves_id_only_in_data_file(rules, monkeypatch, tmp_path):
    _drive(monkeypatch, ["A기업", "B기업"], ids={"A기업": SECRET_ID})
    out = service.select_folder("A", "A기업", rules)
    assert out == {"connected": True, "label": "A기업"}
    _no_secret(json.dumps(out, ensure_ascii=False))
    assert store.path().parent == tmp_path / "data"  # 임시 DATA_DIR 안에만 생김
    saved = store.load()["folders"]["A"]
    assert saved["folder_id"] == SECRET_ID and saved["label"] == "A기업"
    assert set(saved) == {"folder_id", "label", "saved_at"}  # 실명·원래 이름 칸 없음
    assert service.folder_id_for("A", rules) == SECRET_ID


def test_current_folder_does_not_call_drive(rules, monkeypatch):
    calls = _drive(monkeypatch, ["A기업"], ids={"A기업": SECRET_ID})
    assert service.current_folder("A", rules) == {"connected": False, "label": None}
    service.select_folder("A", "A기업", rules)
    calls.clear()
    out = service.current_folder("A", rules)
    assert out == {"connected": True, "label": "A기업"} and calls == []
    _no_secret(json.dumps(out, ensure_ascii=False))


def test_other_shipper_pseudonym_rejected(rules, monkeypatch):
    _drive(monkeypatch, ["A기업", "B기업"], ids={"A기업": SECRET_ID})
    e = _err(service.select_folder, "B", "A기업", rules)
    assert (e.status, e.code) == (400, "not_own_folder")
    assert store.load()["folders"] == {}


def test_unlisted_name_rejected_without_echo(rules, monkeypatch):
    _drive(monkeypatch, ["A기업", SECRET_NAME])
    e = _err(service.select_folder, "A", SECRET_NAME, rules)
    assert (e.status, e.code) == (400, "not_own_folder")
    assert store.load()["folders"] == {}


def test_folder_missing_or_ambiguous(rules, monkeypatch):
    _drive(monkeypatch, ["B기업"])
    e = _err(service.select_folder, "A", "A기업", rules)
    assert (e.status, e.code) == (404, "folder_not_found")
    _drive(monkeypatch, ["A기업", "A기업"], ids={"A기업": SECRET_ID})
    e = _err(service.select_folder, "A", "A기업", rules)
    assert (e.status, e.code) == (409, "folder_ambiguous")
    assert store.load()["folders"] == {}


def test_unknown_shipper(rules, monkeypatch):
    _drive(monkeypatch, ["A기업"])
    assert _err(service.current_folder, "NOPE", rules).status == 404
    assert _err(service.select_folder, "NOPE", "A기업", rules).status == 404
    assert _err(service.select_folder, "../A", "A기업", rules).status == 404
    assert service.folder_id_for("NOPE", rules) is None


def test_shipper_deleted_during_drive_lookup_is_not_saved(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})

    def list_then_delete(folder_id, h):
        shippers.delete_shipper(sid, rules)  # 드라이브 조회 사이에 다른 요청이 화주를 지움
        return [{"id": SECRET_ID, "name": "C기업", "mimeType": FOLDER}]

    monkeypatch.setattr(service.drive, "list_children", list_then_delete)
    e = _err(service.select_folder, sid, "C기업", rules)
    assert e.status == 404
    assert sid not in store.load()["folders"]
    assert service.folder_id_for(sid, rules) is None


def test_new_shipper_connects_own_folder_only(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, ["A기업", "C기업"], ids={"C기업": SECRET_ID})
    assert _err(service.select_folder, sid, "A기업", rules).code == "not_own_folder"
    assert service.select_folder(sid, "C기업", rules) == {"connected": True, "label": "C기업"}
    assert service.folder_id_for(sid, rules) == SECRET_ID


# --- 화주 삭제와 연결 정리 ---
def test_delete_shipper_forgets_link(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, ["C기업"], ids={"C기업": SECRET_ID})
    service.select_folder(sid, "C기업", rules)
    out = shippers.delete_shipper(sid, rules)
    _no_secret(json.dumps(out, ensure_ascii=False))
    assert sid not in store.load()["folders"]
    assert service.folder_id_for(sid, rules) is None


def test_forget_failure_does_not_block_delete_or_leak_id(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, ["C기업"], ids={"C기업": SECRET_ID})
    service.select_folder(sid, "C기업", rules)

    def fail(_sid):
        raise OSError("disk")

    monkeypatch.setattr(shippers.drive_folders, "forget_locked", fail)
    out = shippers.delete_shipper(sid, rules)
    assert out["ok"] is True
    assert not (rules / "shippers" / f"{sid}.json").exists()  # 삭제(백업 이동)는 끝까지 진행
    assert store.load()["folders"][sid]["folder_id"] == SECRET_ID  # 정리 실패로 남은 항목
    assert service.folder_id_for(sid, rules) is None  # 그래도 삭제된 화주의 ID는 돌려주지 않음
    assert _err(service.current_folder, sid, rules).status == 404


def test_default_shippers_cannot_be_deleted_and_keep_link(rules, monkeypatch):
    _drive(monkeypatch, ["A기업"], ids={"A기업": SECRET_ID})
    service.select_folder("A", "A기업", rules)
    for sid in ("A", "B", "a", "b"):
        e = _err(shippers.delete_shipper, sid, rules)
        assert (e.status, e.code) == (409, "default_shipper")
    assert (rules / "shippers" / "A.json").exists() and (rules / "shippers" / "B.json").exists()
    assert service.folder_id_for("A", rules) == SECRET_ID


# --- API 응답 (정상·오류·422) ---
def test_api_responses_never_contain_secrets(rules, monkeypatch):
    """API는 기본 rules 폴더(A·B, 읽기만)를 쓰고, 저장은 임시 DATA_DIR에만 한다."""
    from app.main import app

    _drive(
        monkeypatch,
        ["A기업", "B기업", "처리완료", SECRET_NAME],
        files=["서류.pdf"],
        ids={"A기업": SECRET_ID, "B기업": "SECRET-FOLDER-ID-B", SECRET_NAME: "SECRET-FOLDER-ID-X"},
    )
    c = TestClient(app)
    base = "/api/settings/shippers"

    # 422: 폴더 ID 칸을 같이 보내도 보낸 값·칸 이름이 응답에 없다
    r = c.put(f"{base}/A/drive-folder", json={"label": "A기업", "folder_id": SECRET_ID})
    assert r.status_code == 422
    _no_secret(r.text)
    assert "folder_id" not in r.text and "A기업" not in r.text
    for bad in ({}, {"label": ""}, {"label": "x" * 41}, {"label": SECRET_NAME, "extra": SECRET_ID}):
        r = c.put(f"{base}/A/drive-folder", json=bad)
        assert r.status_code == 422
        _no_secret(r.text)
    assert store.load()["folders"] == {}

    # 400·404: 받은 값을 되돌려주지 않는다
    r = c.put(f"{base}/A/drive-folder", json={"label": SECRET_NAME})
    assert r.status_code == 400
    _no_secret(r.text)
    r = c.put(f"{base}/B/drive-folder", json={"label": "A기업"})
    assert r.status_code == 400
    _no_secret(r.text)
    r = c.get(f"{base}/NOPE/drive-folder")
    assert r.status_code == 404
    _no_secret(r.text)

    # 정상: 가명만
    r = c.put(f"{base}/A/drive-folder", json={"label": "A기업"})
    assert r.status_code == 200 and r.json() == {"connected": True, "label": "A기업"}
    _no_secret(r.text)
    r = c.get(f"{base}/A/drive-folder")
    assert r.json() == {"connected": True, "label": "A기업"}
    _no_secret(r.text)
    r = c.get("/api/settings/drive-folders", params={"shipper_id": "A"})
    assert r.status_code == 200
    _no_secret(r.text)
    assert "서류.pdf" not in r.text and "id-" not in r.text
    assert [f["label"] for f in r.json()["folders"] if f["selectable"]] == ["A기업"]

    assert store.load()["folders"]["A"]["folder_id"] == SECRET_ID  # 서버 파일에만 있음
