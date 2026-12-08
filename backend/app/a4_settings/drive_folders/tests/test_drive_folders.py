"""드라이브 접수 폴더 자동 연결·표시 (mock만).

- 실제 드라이브·토큰은 쓰지 않는다: google_auth.headers·drive.list_children을 가짜로 바꾸고,
  드라이브를 바꾸거나 내려받는 함수는 불리면 실패하게 막는다. token.json은 없는 임시 경로(conftest).
- 임시 rules 복사본·임시 DATA_DIR만 쓴다. 가상 화주·가상 부호(TEST…)·가짜 폴더 ID만 쓴다.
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
INBOX_ID = "test-inbox-id"
SECRET_REAL = "실명회사"  # 화주명 목록에 있는 가상 '실명': 응답에 나오면 안 된다
SECRET_ID = "SECRET-FOLDER-ID-A"
SECRETS = (SECRET_REAL, SECRET_ID, "SECRET-", INBOX_ID, "file-id-")


@pytest.fixture()
def rules(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", INBOX_ID)
    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    d = tmp_path / "rules"
    shutil.copytree(RULES_DIR, d)
    _forbid_drive_writes(monkeypatch)
    monkeypatch.setattr(service.masking, "screen_names", lambda: [SECRET_REAL])
    yield d
    get_settings.cache_clear()


def _forbid_drive_writes(monkeypatch):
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


def _folder(name, fid):
    return {"id": fid, "name": name, "mimeType": FOLDER}


def _file(name, mime="application/pdf", fid=None):
    return {"id": fid or f"file-id-{name}", "name": name, "mimeType": mime}


def _drive(monkeypatch, tree: dict[str, list[dict]]):
    """가짜 드라이브: 폴더 id → 바로 아래 항목. 부른 폴더 id를 기록한다."""
    calls: list[str] = []

    def fake_list(folder_id, h):
        calls.append(folder_id)
        return list(tree.get(folder_id, []))

    monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})
    monkeypatch.setattr(service.drive, "list_children", fake_list)
    return calls


def _standard_tree():
    return {
        INBOX_ID: [
            _folder("A기업", SECRET_ID),
            _folder("B기업", "SECRET-FOLDER-ID-B"),
            _folder("처리완료", "SECRET-FOLDER-ID-DONE"),
            _folder(f"{SECRET_REAL} 원본", "SECRET-FOLDER-ID-X"),
            _file("메모.txt", "text/plain"),
        ],
        SECRET_ID: [
            _folder("새 서류", "SECRET-SUB-1"),
            _file(f"{SECRET_REAL}_CI.pdf"),
            _file("PL.xlsx", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
            _file("현품.jpg", "image/jpeg"),
            _file("기타.docx", "application/octet-stream"),
        ],
        "SECRET-FOLDER-ID-B": [_file("B_PL.xlsx", "application/vnd.ms-excel")],
    }


def _no_secret(text: str) -> None:
    for s in SECRETS:
        assert s not in text


def _err(fn, *a) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*a)
    _no_secret(e.value.message)
    return e.value


# --- 자동 연결과 항목 표시 ---
def test_auto_connects_own_folder_and_lists_items(rules, monkeypatch, tmp_path):
    calls = _drive(monkeypatch, _standard_tree())
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["label"] == "A기업"
    assert out["names_hidden"] is False and out["truncated"] is False
    kinds = [i["kind"] for i in out["items"]]
    assert kinds[0] == "folder"  # 폴더가 먼저, 나머지는 이름순
    assert sorted(kinds) == ["excel", "folder", "image", "other", "pdf"]
    names = [i["name"] for i in out["items"]]
    assert "새 서류" in names and "PL.xlsx" in names
    assert any(n and n.endswith("_CI.pdf") for n in names)  # 이름은 보이되 화주명은 가림
    _no_secret(json.dumps(out, ensure_ascii=False))
    assert all(set(i) == {"name", "kind", "depth"} for i in out["items"])  # ID 칸 없음
    assert calls == [INBOX_ID, SECRET_ID, "SECRET-SUB-1"]  # 접수 폴더 → 자기 폴더 → 그 안 하위 폴더
    saved = store.load()["folders"]["A"]
    assert saved["folder_id"] == SECRET_ID and saved["label"] == "A기업"
    assert store.path().parent == tmp_path / "data"
    assert service.folder_id_for("A", rules) == SECRET_ID


def test_without_mask_list_names_not_sent(rules, monkeypatch):
    """화주명 목록이 없으면 실명을 가릴 수 없으므로 폴더·파일 원문을 보내지 않는다(종류만)."""
    monkeypatch.setattr(service.masking, "screen_names", lambda: [])
    _drive(monkeypatch, _folder_names_tree())
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["names_hidden"] is True
    assert out["items"] and all(i["name"] is None for i in out["items"])
    text = json.dumps(out, ensure_ascii=False)
    _no_secret(text)
    for raw in ("MAEU", "HDMU", "BL001", "처리완료", "Unknown"):
        assert raw not in text  # 원문 표시 우회 없음


def _folder_names_tree(own="A기업", root_id=SECRET_ID):
    return {
        INBOX_ID: [_folder(own, root_id)],
        root_id: [
            _folder("처리완료", "SECRET-N1"),
            _folder("BL001", "SECRET-N2"),  # 영문·숫자 코드
            _folder("MAEU 123456789", "SECRET-N3"),  # B/L 번호(선사 약어 + 숫자)
            _folder("HDMUABC1234567", "SECRET-N4"),  # 붙여 쓴 B/L 번호
            _folder(f"{SECRET_REAL} 2026-12", "SECRET-N5"),  # 실명이 섞인 폴더
            _folder(f"BL002_{SECRET_REAL}", "SECRET-N6"),  # 코드 + 실명
            _folder("A기업_새 서류", "SECRET-N7"),  # 가명
            _folder("Unknown Co", "SECRET-N8"),
            _file(f"{SECRET_REAL}_CI.pdf"),
            _file("PL.xlsx"),
        ],
    }


EXPECTED_FOLDERS = {
    "처리완료",
    "BL001",
    "MAEU 123456789",
    "HDMUABC1234567",
    "[화주] 2026-12",  # 실명 부분만 가림
    "BL002_[화주]",
    "A사_새 서류",  # 가명은 화면 표기(A사)로
    "Unknown Co",
}


def test_folder_names_shown_with_only_real_names_masked(rules, monkeypatch):
    _drive(monkeypatch, _folder_names_tree())
    out = service.auto_folder("A", rules)
    assert out["names_hidden"] is False
    folders = {i["name"] for i in out["items"] if i["kind"] == "folder"}
    assert folders == EXPECTED_FOLDERS  # 코드·B/L 번호도 그대로 보이고 실명만 [화주]
    files = [i["name"] for i in out["items"] if i["kind"] != "folder"]
    assert sorted(files) == ["PL.xlsx", "[화주]_CI.pdf"]  # 파일은 기존대로 가린 이름
    _no_secret(json.dumps(out, ensure_ascii=False))
    assert all(set(i) == {"name", "kind", "depth"} for i in out["items"])  # ID 칸 없음


def test_new_shipper_same_folder_name_rule(rules, monkeypatch):
    # 드라이브 폴더는 화주명이 아니라 서버가 자동으로 정한 내부 가명(첫 신규 화주 = C)으로 찾는다(12/08)
    sid = shippers.create_shipper("TEST000000004", "주식회사 한국무역", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, _folder_names_tree("C기업", "SECRET-FOLDER-ID-D"))
    out = service.auto_folder(sid, rules)
    assert out["status"] == "connected" and out["label"] == "C기업"
    folders = {i["name"] for i in out["items"] if i["kind"] == "folder"}
    assert folders == EXPECTED_FOLDERS  # A·B와 같은 표시 규칙
    _no_secret(json.dumps(out, ensure_ascii=False))
    assert "SECRET-FOLDER-ID-D" not in json.dumps(out)


def test_new_shipper_without_drive_folder_is_not_found(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000005", "E", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, _standard_tree())  # C기업(자동 가명) 폴더 없음
    out = service.auto_folder(sid, rules)
    assert out["status"] == "not_found" and out["label"] == "C기업" and out["items"] == []
    assert service.folder_id_for(sid, rules) is None


def test_other_shipper_gets_own_folder(rules, monkeypatch):
    calls = _drive(monkeypatch, _standard_tree())
    out = service.auto_folder("B", rules)
    assert out["status"] == "connected" and out["label"] == "B기업"
    assert calls == [INBOX_ID, "SECRET-FOLDER-ID-B"]  # A기업 폴더는 열지 않음


def test_not_found_and_ambiguous_do_not_save(rules, monkeypatch):
    _drive(monkeypatch, {INBOX_ID: [_folder("B기업", "SECRET-FOLDER-ID-B")]})
    out = service.auto_folder("A", rules)
    assert out == {
        "status": "not_found",
        "label": "A기업",
        "items": [],
        "truncated": False,
        "names_hidden": False,
    }
    _drive(monkeypatch, {INBOX_ID: [_folder("A기업", SECRET_ID), _folder("A기업", "SECRET-2")]})
    out = service.auto_folder("A", rules)
    assert out["status"] == "ambiguous" and out["items"] == []
    assert store.load()["folders"] == {}


def test_login_required(rules, monkeypatch):
    monkeypatch.setattr(service.google_auth, "headers", lambda: None)
    e = _err(service.auto_folder, "A", rules)
    assert (e.status, e.code) == (409, "google_login_required")


def test_not_configured(rules, monkeypatch):
    _drive(monkeypatch, _standard_tree())
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "")
    from app.core.config import get_settings

    get_settings.cache_clear()
    e = _err(service.auto_folder, "A", rules)
    assert (e.status, e.code) == (409, "folder_not_configured")


def test_drive_error(rules, monkeypatch):
    _drive(monkeypatch, {})

    def boom(folder_id, h):
        raise httpx.ConnectError("x")

    monkeypatch.setattr(service.drive, "list_children", boom)
    e = _err(service.auto_folder, "A", rules)
    assert (e.status, e.code) == (502, "google_error")


def test_new_shipper_connects_its_pseudonym_folder(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    tree = _standard_tree()
    tree[INBOX_ID].append(_folder("C기업", "SECRET-FOLDER-ID-C"))
    tree["SECRET-FOLDER-ID-C"] = [_file("C_BL.pdf")]
    _drive(monkeypatch, tree)
    out = service.auto_folder(sid, rules)
    assert out["status"] == "connected" and out["label"] == "C기업"
    assert [i["name"] for i in out["items"]] == ["C_BL.pdf"]


def test_deleted_shipper_404_and_link_forgotten(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    tree = {INBOX_ID: [_folder("C기업", "SECRET-FOLDER-ID-C")], "SECRET-FOLDER-ID-C": []}
    _drive(monkeypatch, tree)
    service.auto_folder(sid, rules)
    assert sid in store.load()["folders"]
    shippers.delete_shipper(sid, rules)
    assert sid not in store.load()["folders"]  # 삭제 시 연결 정보 정리
    assert service.folder_id_for(sid, rules) is None
    assert _err(service.auto_folder, sid, rules).status == 404


def test_unknown_or_bad_id_404(rules, monkeypatch):
    _drive(monkeypatch, _standard_tree())
    for sid in ("NOPE", "../A", ""):
        assert _err(service.auto_folder, sid, rules).status == 404


def test_saves_only_when_changed(rules, monkeypatch):
    _drive(monkeypatch, _standard_tree())
    saves = {"n": 0}
    real = store.save

    def counting(data):
        saves["n"] += 1
        real(data)

    monkeypatch.setattr(service.store, "save", counting)
    service.auto_folder("A", rules)
    service.auto_folder("A", rules)
    assert saves["n"] == 1  # 같은 폴더면 다시 쓰지 않음
    tree = _standard_tree()
    tree[INBOX_ID][0] = _folder("A기업", "SECRET-FOLDER-ID-A2")  # 폴더가 새로 만들어진 경우
    tree["SECRET-FOLDER-ID-A2"] = []
    _drive(monkeypatch, tree)
    service.auto_folder("A", rules)
    assert saves["n"] == 2 and service.folder_id_for("A", rules) == "SECRET-FOLDER-ID-A2"


def test_truncated_over_limit(rules, monkeypatch):
    tree = _standard_tree()
    tree[SECRET_ID] = [_file(f"f{i:03d}.pdf") for i in range(service.MAX_ITEMS + 5)]
    _drive(monkeypatch, tree)
    out = service.auto_folder("A", rules)
    assert len(out["items"]) == service.MAX_ITEMS and out["truncated"] is True


def test_shipper_deleted_during_lookup_not_saved(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})

    def list_then_delete(folder_id, h):
        shippers.delete_shipper(sid, rules)  # 조회 사이에 다른 요청이 화주를 지움
        return [_folder("C기업", "SECRET-FOLDER-ID-C")]

    monkeypatch.setattr(service.drive, "list_children", list_then_delete)
    assert _err(service.auto_folder, sid, rules).status == 404
    assert sid not in store.load()["folders"]


def _deep_tree():
    """실제 구조와 같은 모양: A기업 → 묶음 폴더 → 건별 폴더 2개 → 서류 / 깊이 4 폴더는 열지 않아야 함."""
    return {
        INBOX_ID: [_folder("A기업", SECRET_ID), _folder("B기업", "SECRET-FOLDER-ID-B")],
        SECRET_ID: [_folder("묶음", "SECRET-L1")],
        "SECRET-L1": [_folder("BL001", "SECRET-L2-1"), _folder("BL002", "SECRET-L2-2")],
        "SECRET-L2-1": [
            _file(f"{SECRET_REAL}_CI.pdf"),
            _file("PL.xlsx", "application/vnd.ms-excel"),
        ],
        "SECRET-L2-2": [_folder("더깊음", "SECRET-L3"), _file("BL.pdf")],
        "SECRET-L3": [_file("깊이4.pdf")],
        "SECRET-FOLDER-ID-B": [_file("B_PL.xlsx")],
    }


def test_walks_to_depth3_documents_inside_own_folder_only(rules, monkeypatch):
    calls = _drive(monkeypatch, _deep_tree())
    out = service.auto_folder("A", rules)
    view = [(i["depth"], i["kind"], i["name"]) for i in out["items"]]
    assert view[0] == (1, "folder", "묶음")
    assert (2, "folder", "BL001") in view and (2, "folder", "BL002") in view
    assert (3, "excel", "PL.xlsx") in view and (3, "pdf", "BL.pdf") in view
    assert any(d == 3 and k == "pdf" and n and n.endswith("_CI.pdf") for d, k, n in view)
    assert (3, "folder", "더깊음") in view  # 깊이 3의 폴더는 보이되
    assert "SECRET-L3" not in calls  # 그 안(깊이 4)은 열지 않는다
    assert not any(n == "깊이4.pdf" for _, _, n in view)
    assert "SECRET-FOLDER-ID-B" not in calls  # 다른 화주 폴더는 열지 않는다
    assert set(calls) <= {INBOX_ID, SECRET_ID, "SECRET-L1", "SECRET-L2-1", "SECRET-L2-2"}
    # 폴더 바로 다음에 그 안 항목이 온다(화면 들여쓰기용)
    i = view.index((2, "folder", "BL001"))
    assert view[i + 1][0] == 3
    _no_secret(json.dumps(out, ensure_ascii=False))


def test_folder_open_limit(rules, monkeypatch):
    n = service.MAX_FOLDERS + 10
    tree = {
        INBOX_ID: [_folder("A기업", SECRET_ID)],
        SECRET_ID: [_folder("묶음", "SECRET-L1")],
        "SECRET-L1": [_folder(f"BL{i:03d}", f"SECRET-L2-{i}") for i in range(n)],
    }
    for i in range(n):
        tree[f"SECRET-L2-{i}"] = [_file(f"doc{i:03d}.pdf")]
    calls = _drive(monkeypatch, tree)
    out = service.auto_folder("A", rules)
    assert out["truncated"] is True
    assert len(calls) - 1 <= service.MAX_FOLDERS + 1  # 접수 폴더 1번 + 화주 폴더 포함 상한
    _no_secret(json.dumps(out, ensure_ascii=False))


# --- API 응답 ---
def test_api_response_has_no_ids_or_real_names(rules, monkeypatch):
    """API는 실제 저장소 rules(A·B, 읽기만)를 쓰고 저장은 임시 DATA_DIR에만 한다."""
    from app.main import app

    _drive(monkeypatch, _standard_tree())
    c = TestClient(app)
    r = c.get("/api/settings/shippers/A/drive-folder")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "connected"
    assert body["label"] == "A사"  # 화면 미들웨어가 'A기업'을 'A사'로 바꿔 보인다(HS 결정 11/30)
    _no_secret(r.text)
    r = c.get("/api/settings/shippers/NOPE/drive-folder")
    assert r.status_code == 404
    _no_secret(r.text)
    monkeypatch.setattr(service.google_auth, "headers", lambda: None)
    r = c.get("/api/settings/shippers/A/drive-folder")
    assert r.status_code == 409 and r.json()["error"]["code"] == "google_login_required"
    _no_secret(r.text)
