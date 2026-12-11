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

    # 폴더 한 개 조회(저장된 연결 확인)는 기본으로 '없음(404)'. 필요한 테스트는 _meta로 바꾼다. GET만 허용
    def no_meta(method, url, **kw):
        assert method == "GET"
        return httpx.Response(404, json={"error": "x"})

    monkeypatch.setattr(service.drive, "google_request", no_meta)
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
    assert all(set(i) == {"name", "kind", "depth", "done"} for i in out["items"])  # ID 칸 없음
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
    for raw in ("MAEU", "HDMU", "BL001", "Unknown"):
        assert raw not in text  # 원문 표시 우회 없음
    assert out["excluded"] == []  # 12/09: 처리완료는 제외하지 않고 접수 건에 표시
    done = [i for i in out["items"] if i["done"]]
    assert done and all(i["name"] is None for i in done)  # 처리완료도 이름 숨김 규칙은 같음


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


EXPECTED_FOLDERS = {  # 처리완료도 접수 건에 표시(12/09, done=True)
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
    assert out["excluded"] == [] and out["product_items"] == []
    assert [i["name"] for i in out["items"] if i["done"]] == ["처리완료"]
    assert out["items"][-1]["name"] == "처리완료"  # 새 접수 건 뒤에
    files = [i["name"] for i in out["items"] if i["kind"] != "folder"]
    assert sorted(files) == ["PL.xlsx", "[화주]_CI.pdf"]  # 파일은 기존대로 가린 이름
    _no_secret(json.dumps(out, ensure_ascii=False))
    assert all(set(i) == {"name", "kind", "depth", "done"} for i in out["items"])  # ID 칸 없음


def test_new_shipper_same_folder_name_rule(rules, monkeypatch):
    # 12/11: 드라이브 폴더는 사용자가 입력한 화주명('C사')으로 찾는다. 자료가 든 폴더는 확인 뒤에만 연결
    sid = shippers.create_shipper("TEST000000004", "C사", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, _folder_names_tree("C사", "SECRET-FOLDER-ID-D"))
    first = service.auto_folder(sid, rules)
    assert first["status"] == "confirm_needed" and first["label"] == "C사" and first["items"] == []
    assert service.folder_id_for(sid, rules) is None  # 확인 전에는 연결하지 않음
    assert "SECRET-FOLDER-ID-D" not in json.dumps(first)  # 토큰만, 폴더 ID 없음
    assert service.auto_folder(sid, rules, confirm_token="wrong")  # 틀린 토큰 → 연결 안 함
    assert service.folder_id_for(sid, rules) is None
    out = service.auto_folder(sid, rules, confirm_token=first["confirm_token"])
    assert out["status"] == "connected" and out["label"] == "C사"
    assert service.folder_id_for(sid, rules) == "SECRET-FOLDER-ID-D"
    folders = {i["name"] for i in out["items"] if i["kind"] == "folder"}
    assert folders == EXPECTED_FOLDERS  # A·B와 같은 표시 규칙
    _no_secret(json.dumps(out, ensure_ascii=False))
    assert "SECRET-FOLDER-ID-D" not in json.dumps(out)
    assert service.auto_folder(sid, rules)["status"] == "connected"  # 한 번 연결하면 다시 묻지 않음


def test_new_shipper_without_drive_folder_is_not_found(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000005", "E사", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, _standard_tree())  # 'E사'(입력한 화주명) 폴더 없음
    out = service.auto_folder(sid, rules)
    assert out["status"] == "not_found" and out["label"] == "E사" and out["items"] == []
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
        "label": "A사·A기업·A",
        "items": [],
        "product_items": [],
        "excluded": [],
        "truncated": False,
        "names_hidden": False,
        "setup": None,  # 기본 화주는 드라이브 준비 대상 아님(12/11)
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
    # 12/08 LSY(core/config): 접수 폴더가 비면 연습용 드라이브(DRIVE_WRITE_FOLDER_ID)를 대신 쓴다 → 둘 다 비어야 미설정
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "")
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "")
    from app.core.config import get_settings

    get_settings.cache_clear()
    e = _err(service.auto_folder, "A", rules)
    assert (e.status, e.code) == (409, "folder_not_configured")


def test_write_folder_used_when_inbox_empty(rules, monkeypatch):
    calls = _drive(monkeypatch, {"test-write-id": [_folder("A사", "ID-SA")], "ID-SA": []})
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "")
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "test-write-id")
    from app.core.config import get_settings

    get_settings.cache_clear()
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["label"] == "A사"
    assert calls[0] == "test-write-id"


def test_drive_error(rules, monkeypatch):
    _drive(monkeypatch, {})

    def boom(folder_id, h):
        raise httpx.ConnectError("x")

    monkeypatch.setattr(service.drive, "list_children", boom)
    e = _err(service.auto_folder, "A", rules)
    assert (e.status, e.code) == (502, "google_error")


def test_new_shipper_connects_its_entered_name_folder(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    tree = _standard_tree()
    tree[INBOX_ID].append(_folder("C 사", "SECRET-FOLDER-ID-C"))  # 띄어쓰기만 다름
    tree["SECRET-FOLDER-ID-C"] = [_file("C_BL.pdf")]
    _drive(monkeypatch, tree)
    token = service.auto_folder(sid, rules)["confirm_token"]
    out = service.auto_folder(sid, rules, confirm_token=token)
    assert out["status"] == "connected" and out["label"] == "C사"
    assert [i["name"] for i in out["items"]] == ["C_BL.pdf"]


def test_deleted_shipper_404_and_link_forgotten(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    tree = {INBOX_ID: [_folder("C사", "SECRET-FOLDER-ID-C")], "SECRET-FOLDER-ID-C": []}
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
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})

    def list_then_delete(folder_id, h):
        shippers.delete_shipper(sid, rules)  # 조회 사이에 다른 요청이 화주를 지움
        return [_folder("C사", "SECRET-FOLDER-ID-C")]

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


# --- 폴더 이름 검색 순서: A사 → A기업 → A (12/08), 기존 연결 유지 ---
def _tree(*folders):
    return {INBOX_ID: [_folder(n, fid) for n, fid in folders], **{fid: [] for _, fid in folders}}


@pytest.mark.parametrize(
    ("folders", "label", "fid"),
    [
        ([("A기업", "ID-GI"), ("A", "ID-BARE"), ("A사", "ID-SA")], "A사", "ID-SA"),  # 다 있으면 A사
        ([("A", "ID-BARE"), ("A기업", "ID-GI")], "A기업", "ID-GI"),  # A사 없으면 A기업
        ([("A", "ID-BARE"), ("B사", "ID-B")], "A", "ID-BARE"),  # 둘 다 없으면 A
    ],
)
def test_search_order_sa_then_gieop_then_bare(rules, monkeypatch, folders, label, fid):
    _drive(monkeypatch, _tree(*folders))
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["label"] == label
    assert store.load()["folders"]["A"] == {
        **store.load()["folders"]["A"],
        "folder_id": fid,
        "label": label,
    }
    assert service.folder_id_for("A", rules) == fid


def test_new_shipper_uses_entered_name_not_internal_alias_and_b_unchanged(rules, monkeypatch):
    # 12/11: 신규 화주는 입력한 화주명으로 찾는다(내부 가명 C사 폴더가 있어도 쓰지 않음). B사는 예전 가명 기준 그대로
    sid = shippers.create_shipper("TEST000000006", "가상 무역 상사", rules)["settings"][
        "shipper_id"
    ]
    assert service.folder_labels("B", rules) == ["B사", "B기업", "B"]
    assert service.folder_labels(sid, rules) == ["가상 무역 상사"]
    _drive(
        monkeypatch,
        _tree(
            ("가상  무역 상사", "ID-NAME"), ("C기업", "ID-CG"), ("C사", "ID-CS"), ("B기업", "ID-BG")
        ),
    )
    out = service.auto_folder(sid, rules)
    assert out["status"] == "connected" and out["label"] == "가상 무역 상사"  # 빈 폴더 → 바로 연결
    assert service.folder_id_for(sid, rules) == "ID-NAME"
    assert service.auto_folder("B", rules)["label"] == "B기업"


def test_existing_link_kept_when_higher_priority_folder_appears(rules, monkeypatch):
    """예전에 A기업에 연결돼 있으면, A사 폴더가 새로 생겨도 저장된 연결(같은 ID·같은 이름)을 그대로 쓴다."""
    _drive(monkeypatch, _tree(("A기업", "ID-OLD")))
    assert service.auto_folder("A", rules)["label"] == "A기업"
    saved_at = store.load()["folders"]["A"]["saved_at"]
    _drive(monkeypatch, _tree(("A사", "ID-NEW"), ("A기업", "ID-OLD")))
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["label"] == "A기업"
    assert store.load()["folders"]["A"] == {
        "folder_id": "ID-OLD",
        "label": "A기업",
        "saved_at": saved_at,
    }  # 다시 쓰지 않음
    assert service.folder_id_for("A", rules) == "ID-OLD"


def test_legacy_saved_gieop_link_still_valid(rules, monkeypatch):
    """예전 기준(label=A기업)으로 저장된 연결은 드라이브를 다시 부르지 않아도 유효하다."""
    with service.registry.locked():
        store.save(
            {
                "version": 1,
                "folders": {"A": {"folder_id": "ID-OLD", "label": "A기업", "saved_at": "x"}},
            }
        )
    assert service.folder_id_for("A", rules) == "ID-OLD"
    with service.registry.locked():
        store.save(
            {"version": 1, "folders": {"A": {"folder_id": "ID-X", "label": "B사", "saved_at": "x"}}}
        )
    # 12/11: 폴더 ID로 저장된 연결은 이름을 보지 않는다(쓸 수 있는지는 드라이브를 읽는 resolve·open_url이 확인)
    assert service.folder_id_for("A", rules) == "ID-X"
    assert service.folder_id_for("NOPE", rules) is None  # 없는 화주면 None


def test_stale_link_re_searched_with_new_priority(rules, monkeypatch):
    """저장된 폴더가 없어지면 새로 찾고, 이때는 A사를 우선한다. 같은 ID가 이름만 바뀌었으면 그대로 둔다(12/11)."""
    with service.registry.locked():
        store.save(
            {
                "version": 1,
                "folders": {"A": {"folder_id": "ID-GONE", "label": "A기업", "saved_at": "x"}},
            }
        )
    _drive(monkeypatch, _tree(("A사", "ID-SA"), ("A기업", "ID-GI2")))  # 예전 ID 폴더 없음
    out = service.auto_folder("A", rules)
    assert out["label"] == "A사" and store.load()["folders"]["A"]["folder_id"] == "ID-SA"
    _drive(monkeypatch, _tree(("A 예전", "ID-SA"), ("A기업", "ID-GI2")))  # 같은 ID지만 이름이 바뀜
    out = service.auto_folder("A", rules)
    assert out["label"] == "A 예전" and service.folder_id_for("A", rules) == "ID-SA"


def test_ambiguous_top_name_does_not_fall_back(rules, monkeypatch):
    _drive(monkeypatch, _tree(("A사", "ID-1"), ("A사", "ID-2"), ("A기업", "ID-GI")))
    out = service.auto_folder("A", rules)
    assert out["status"] == "ambiguous" and out["label"] == "A사"
    assert store.load()["folders"] == {}


# --- 목록 분류(12/08): 접수 건 / 제품 자료 / 제외(결과물·처리완료) ---
PRODUCT_DIR = "현품사진 및 한글표시 사항"


def _classified_tree():
    return {
        INBOX_ID: [_folder("A사", "R")],
        "R": [
            _folder("MAEU240512 오사카행", "S1"),  # 숫자가 아닌 선적 건 폴더
            _folder("2026-12 2차", "S2"),
            _folder("3", "S3"),  # 숫자 폴더도 그대로
            _folder(PRODUCT_DIR, "P"),
            _folder("결과물", "OUT"),
            _folder("처리 완료", "DONE"),  # 띄어쓰기가 달라도 처리완료(조회용 표시)
            _file("메모.pdf"),  # 화주 폴더 바로 아래 파일 = 접수 건
        ],
        "S1": [_file("CI.pdf"), _folder("원본", "S1a")],
        "S1a": [_file("BL.pdf")],
        "S2": [_file("PL.xlsx")],
        "S3": [],
        "P": [_folder("RC-100", "P1"), _file("라벨.jpg", "image/jpeg")],
        "P1": [_file("현품.jpg", "image/jpeg")],
        "OUT": [_file("품목사항.xlsx"), _folder("12월", "OUT1")],
        "OUT1": [_file("묶음.xlsx")],
        "DONE": [_folder("끝난 건 7", "DONE1")],
        "DONE1": [_file("끝난CI.pdf")],
    }


def _record_submissions(monkeypatch) -> list[list[str]]:
    """깊이마다 pool.map에 '제출한' 폴더 id 순서를 기록한다. 조회는 진짜 스레드 풀(WORKERS개)로 그대로 돈다.
    스레드가 실제로 끝나는 순서는 보장되지 않으므로(간헐 실패, PR #73 리뷰) 실행 순서 대신 제출 순서를 본다.
    조회 제한(MAX_FOLDERS)도 이 제출 목록 앞에서부터 자르므로 우선순위는 제출 순서로 보장된다."""
    submitted: list[list[str]] = []
    real_pool = service.ThreadPoolExecutor

    class RecordingPool(real_pool):
        def map(self, fn, *iterables, **kw):
            ids = list(iterables[0])
            submitted.append(ids)
            return super().map(fn, ids, *iterables[1:], **kw)

    monkeypatch.setattr(service, "ThreadPoolExecutor", RecordingPool)
    return submitted


def test_intake_product_and_excluded_areas(rules, monkeypatch):
    calls = _drive(monkeypatch, _classified_tree())
    submitted = _record_submissions(monkeypatch)
    out = service.auto_folder("A", rules)
    done = [(i["depth"], i["name"]) for i in out["items"] if i["done"]]
    # 처리완료(12/09): 접수 건 끝에 done=True로, 하위 폴더·파일도 같이(조회용, 새 접수 건과 구분)
    assert done == [(1, "처리 완료"), (2, "끝난 건 7"), (3, "끝난CI.pdf")]
    assert out["items"][-3:] == [i for i in out["items"] if i["done"]]
    intake = [(i["depth"], i["name"]) for i in out["items"] if not i["done"]]
    product = [(i["depth"], i["name"]) for i in out["product_items"]]
    assert intake == [
        (1, "2026-12 2차"),
        (2, "PL.xlsx"),
        (1, "3"),
        (1, "MAEU240512 오사카행"),
        (2, "원본"),
        (3, "BL.pdf"),
        (2, "CI.pdf"),
        (1, "메모.pdf"),
    ]
    assert product == [(1, PRODUCT_DIR), (2, "RC-100"), (3, "현품.jpg"), (2, "라벨.jpg")]
    names = {n for _, n in intake + product}
    assert not names & {"결과물", "품목사항.xlsx", "12월", "묶음.xlsx"}  # 결과물만 제외
    assert not {n for _, n in product} & {
        n for _, n in intake
    }  # 제품 자료를 접수 건에 중복 표시하지 않음
    assert out["excluded"] == ["결과물"]
    assert all(not i["done"] for i in out["product_items"])
    assert not {"OUT", "OUT1"} & set(calls)  # 결과물은 열지도 않음
    assert {"S1", "S1a", "S2", "S3", "P", "P1", "DONE", "DONE1"} <= set(calls)  # 나머지는 모두 열림
    # 화주 폴더 바로 아래(깊이 2) 제출 순서: 제품 자료 → 새 접수 건 → 처리완료(조회 제한에 밀리지 않게). 결과물은 제출 안 함
    level2 = next(ids for ids in submitted if "P" in ids)
    assert level2[0] == "P" and level2[-1] == "DONE"
    assert set(level2[1:-1]) == {"S1", "S2", "S3"} and "OUT" not in level2


def test_product_folder_name_ignores_spaces(rules, monkeypatch):
    _drive(
        monkeypatch,
        {INBOX_ID: [_folder("A사", "R")], "R": [_folder("현품사진및한글표시사항", "P")], "P": []},
    )
    out = service.auto_folder("A", rules)
    assert [i["name"] for i in out["product_items"]] == ["현품사진및한글표시사항"] and out[
        "items"
    ] == []


def test_empty_areas_reported_separately(rules, monkeypatch):
    _drive(
        monkeypatch,
        {
            INBOX_ID: [_folder("A사", "R")],
            "R": [_folder("결과물", "OUT")],
            "OUT": [_file("x.xlsx")],
        },
    )
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["items"] == [] and out["product_items"] == []
    assert out["excluded"] == ["결과물"]


def test_limits_kept_with_areas(rules, monkeypatch):
    monkeypatch.setattr(service, "MAX_FOLDERS", 2)
    tree = {
        INBOX_ID: [_folder("A사", "R")],
        "R": [_folder(f"선적{i}", f"S{i}") for i in range(4)] + [_folder(PRODUCT_DIR, "P")],
    }
    tree.update({f"S{i}": [_file(f"CI{i}.pdf")] for i in range(4)})
    tree["P"] = [_file("라벨.jpg", "image/jpeg")]
    _drive(monkeypatch, tree)
    out = service.auto_folder("A", rules)
    assert out["truncated"] is True
    assert [i["name"] for i in out["product_items"]] == [
        PRODUCT_DIR,
        "라벨.jpg",
    ]  # 제품 자료는 먼저 열림
    monkeypatch.setattr(service, "MAX_FOLDERS", 80)
    monkeypatch.setattr(service, "MAX_ITEMS", 3)
    out = service.auto_folder("A", rules)
    assert out["truncated"] is True and len(out["items"]) + len(out["product_items"]) == 3


def test_only_done_folder_is_still_listed(rules, monkeypatch):
    """처리완료만 있으면 새 접수 건은 0개지만 처리완료 폴더는 목록에 있다(화면은 '새 접수 건 없음' + 목록)."""
    _drive(
        monkeypatch,
        {INBOX_ID: [_folder("A사", "R")], "R": [_folder("처리완료", "D")], "D": [_file("CI.pdf")]},
    )
    out = service.auto_folder("A", rules)
    assert [(i["name"], i["done"]) for i in out["items"]] == [("처리완료", True), ("CI.pdf", True)]
    assert out["excluded"] == []


# --- [폴더 열기] 연결 폴더 열기 주소 (12/09) ---
def _meta(monkeypatch, by_id: dict[str, dict | int]):
    """가짜 폴더 정보: id → {name, mimeType, trashed, parents} 또는 HTTP 상태 코드. GET만 허용(드라이브 변경 없음).
    parents를 주지 않으면 접수 폴더 바로 아래로 본다."""
    seen: list[tuple[str, str]] = []

    def fake_request(method, url, **kw):
        seen.append((method, url))
        assert method == "GET"
        fid = url.rsplit("/", 1)[-1]
        got = by_id.get(fid, 404)
        if isinstance(got, int):
            return httpx.Response(got, json={"error": "x"})
        body = {"id": fid, "mimeType": FOLDER, "trashed": False, "parents": [INBOX_ID], **got}
        return httpx.Response(200, json=body)

    monkeypatch.setattr(service.drive, "google_request", fake_request)
    return seen


def _two_shipper_tree():
    return {
        INBOX_ID: [_folder("A사", "ID-A"), _folder("B기업", "ID-B")],
        "ID-A": [_file("CI.pdf")],
        "ID-B": [_file("PL.pdf")],
    }


def test_open_url_gives_each_shippers_own_folder(rules, monkeypatch):
    _drive(monkeypatch, _two_shipper_tree())
    seen = _meta(monkeypatch, {"ID-A": {"name": "A사"}, "ID-B": {"name": "B기업"}})
    for sid in ("A", "B"):
        service.auto_folder(sid, rules)  # 화면이 목록을 불러 연결(저장)한 뒤
    a = service.open_url("A", rules)
    b = service.open_url("B", rules)
    assert a == {"label": "A사", "url": "https://drive.google.com/drive/folders/ID-A"}
    assert b == {"label": "B기업", "url": "https://drive.google.com/drive/folders/ID-B"}
    assert INBOX_ID not in a["url"] + b["url"]  # 상위 공용 폴더가 아니라 화주 폴더
    assert all(m == "GET" for m, _ in seen)


def test_open_url_new_shipper_uses_entered_name_folder(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000007", "가상 상사", rules)["settings"]["shipper_id"]
    _drive(
        monkeypatch,
        {INBOX_ID: [_folder("C사", "ID-ALIAS"), _folder("가상 상사", "ID-C")], "ID-C": []},
    )
    _meta(monkeypatch, {"ID-C": {"name": "가상 상사"}})
    service.auto_folder(sid, rules)
    assert service.open_url(sid, rules)["url"].endswith("/ID-C")


def test_open_url_not_linked_or_login_or_missing_shipper(rules, monkeypatch):
    _drive(monkeypatch, {INBOX_ID: []})
    _meta(monkeypatch, {})
    e = _err(service.open_url, "A", rules)  # 연결 저장 없음
    assert (e.status, e.code) == (409, "folder_not_linked")
    monkeypatch.setattr(service.google_auth, "headers", lambda: None)
    e = _err(service.open_url, "A", rules)
    assert (e.status, e.code) == (409, "google_login_required")
    e = _err(service.open_url, "NOPE", rules)
    assert e.status == 404


@pytest.mark.parametrize(
    "meta",
    [
        404,
        403,
        {"name": "A사", "trashed": True},
        {"name": "A사", "mimeType": "application/pdf"},
    ],
)
def test_open_url_unavailable_folder(rules, monkeypatch, meta):
    _drive(monkeypatch, _two_shipper_tree())
    service.auto_folder("A", rules)
    _meta(monkeypatch, {"ID-A": meta})
    e = _err(service.open_url, "A", rules)
    assert (e.status, e.code) == (409, "folder_unavailable")
    assert "ID-A" not in e.message


def test_open_url_renamed_linked_folder_still_opens(rules, monkeypatch):
    """12/11: 연결한 폴더 이름이 지금 후보와 달라도(이름 바뀜) 접수 폴더 아래·휴지통 밖이면 연다."""
    _drive(monkeypatch, _two_shipper_tree())
    service.auto_folder("A", rules)
    _meta(monkeypatch, {"ID-A": {"name": "A사 예전"}})
    out = service.open_url("A", rules)
    assert out["label"] == "A사 예전" and out["url"].endswith("ID-A")


def test_open_url_drive_error_message_has_no_id(rules, monkeypatch):
    _drive(monkeypatch, _two_shipper_tree())
    service.auto_folder("A", rules)
    _meta(monkeypatch, {"ID-A": 500})
    e = _err(service.open_url, "A", rules)
    assert (e.status, e.code) == (502, "google_error") and "ID-A" not in e.message


def test_open_url_never_opens_inbox_root(rules, monkeypatch):
    with service.registry.locked():
        store.save(
            {
                "version": 1,
                "folders": {"A": {"folder_id": INBOX_ID, "label": "A사", "saved_at": "x"}},
            }
        )
    _drive(monkeypatch, {INBOX_ID: []})
    _meta(monkeypatch, {INBOX_ID: {"name": "A사"}})
    assert _err(service.open_url, "A", rules).code == "folder_not_linked"


def test_open_url_api(rules, monkeypatch):
    from app.main import app

    _drive(monkeypatch, _two_shipper_tree())
    _meta(monkeypatch, {"ID-A": {"name": "A사"}})
    c = TestClient(app)
    assert c.get("/api/settings/shippers/A/drive-folder").json()["status"] == "connected"
    r = c.get("/api/settings/shippers/A/drive-folder/open-url")
    assert r.status_code == 200 and r.json()["url"].endswith("/ID-A")
    r = c.get("/api/settings/shippers/B/drive-folder/open-url")  # B는 아직 연결 안 함
    assert r.status_code == 409 and r.json()["error"]["code"] == "folder_not_linked"


# --- 기존 연결 유지·재연결 (12/09 보완) ---
def _saved(fid, label):
    with service.registry.locked():
        store.save(
            {"version": 1, "folders": {"A": {"folder_id": fid, "label": label, "saved_at": "x"}}}
        )


def _entry():
    return store.load()["folders"].get("A")


def test_renamed_to_allowed_name_keeps_same_id_and_updates_label(rules, monkeypatch):
    """A기업 → A사로 이름만 바뀌면 같은 ID를 유지하고 저장된 이름만 고친다. 같은 이름의 새 A사가 따로 있어도 옮기지 않음."""
    _saved("ID-OLD", "A기업")
    _drive(monkeypatch, _tree(("A사", "ID-OLD"), ("A사", "ID-NEW")))
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["label"] == "A사"
    assert _entry()["folder_id"] == "ID-OLD" and _entry()["label"] == "A사"
    _meta(monkeypatch, {"ID-OLD": {"name": "A사"}})
    assert service.open_url("A", rules) == {
        "label": "A사",
        "url": "https://drive.google.com/drive/folders/ID-OLD",
    }


def test_open_url_accepts_allowed_rename_before_reload(rules, monkeypatch):
    """[다시 불러오기] 전에 이름이 A사 → A기업(허용된 이름)으로 바뀌어도 같은 ID 폴더를 연다."""
    _saved("ID-OLD", "A사")
    _drive(monkeypatch, {INBOX_ID: []})
    _meta(monkeypatch, {"ID-OLD": {"name": "A기업"}})
    assert service.open_url("A", rules)["url"].endswith("/ID-OLD")


def test_valid_link_not_listed_is_checked_directly_and_kept(rules, monkeypatch):
    """목록 상한 등으로 접수 폴더 목록에 안 보여도, 직접 확인해 접수 폴더 아래 허용된 이름이면 유지(A사가 새로 있어도)."""
    _saved("ID-OLD", "A기업")
    _drive(monkeypatch, _tree(("A사", "ID-NEW")))
    seen = _meta(monkeypatch, {"ID-OLD": {"name": "A기업"}})
    out = service.auto_folder("A", rules)
    assert out["label"] == "A기업" and _entry()["folder_id"] == "ID-OLD"
    assert seen and all(m == "GET" for m, _ in seen)


@pytest.mark.parametrize(
    "meta",
    [
        404,  # 지워짐
        {"name": "A기업", "trashed": True},  # 휴지통
        {"name": "A기업", "parents": ["SOMEWHERE-ELSE"]},  # 접수 폴더 밖으로 옮겨짐
    ],
)
def test_invalid_link_re_searched_in_order(rules, monkeypatch, meta):
    _saved("ID-OLD", "A기업")
    _drive(monkeypatch, _tree(("A", "ID-PLAIN"), ("A기업", "ID-GI")))
    _meta(monkeypatch, {"ID-OLD": meta})
    out = service.auto_folder("A", rules)
    assert out["status"] == "connected" and out["label"] == "A기업"  # A사가 없으니 다음 순위
    assert _entry() == {**_entry(), "folder_id": "ID-GI", "label": "A기업"}


@pytest.mark.parametrize(
    "tree,status", [((("A사", "ID-1"), ("A사", "ID-2")), "ambiguous"), ((), "not_found")]
)
def test_invalid_link_dropped_when_new_candidate_not_unique(rules, monkeypatch, tree, status):
    """예전 폴더가 유효하지 않고 새 후보가 여러 개·없음이면 임의로 고르지 않고, 예전 연결은 지워 열지 않는다."""
    _saved("ID-OLD", "A기업")
    _drive(monkeypatch, _tree(*tree))
    _meta(monkeypatch, {"ID-OLD": {"name": "A기업", "trashed": True}})
    assert service.auto_folder("A", rules)["status"] == status
    assert _entry() is None
    assert _err(service.open_url, "A", rules).code == "folder_not_linked"


@pytest.mark.parametrize("meta,code", [(403, "folder_check_denied"), (500, "google_error")])
def test_permission_or_drive_error_keeps_link(rules, monkeypatch, meta, code):
    """저장된 폴더를 확인하다 권한 오류·드라이브 오류가 나면 새 A사가 있어도 덮어쓰지 않고 오류로 끝낸다."""
    _saved("ID-OLD", "A기업")
    before = _entry()
    _drive(monkeypatch, _tree(("A사", "ID-NEW")))
    _meta(monkeypatch, {"ID-OLD": meta})
    e = _err(service.auto_folder, "A", rules)
    assert e.code == code and "ID-" not in e.message
    assert _entry() == before


def test_network_error_or_login_expired_keeps_link(rules, monkeypatch):
    _saved("ID-OLD", "A기업")
    before = _entry()
    _drive(monkeypatch, _tree(("A사", "ID-NEW")))

    def down(folder_id, h):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(service.drive, "list_children", down)
    assert _err(service.auto_folder, "A", rules).code == "google_error"
    assert _entry() == before
    monkeypatch.setattr(service.google_auth, "headers", lambda: None)
    assert _err(service.auto_folder, "A", rules).code == "google_login_required"
    assert _entry() == before


def test_open_url_refuses_folder_moved_out_of_inbox(rules, monkeypatch):
    _saved("ID-OLD", "A사")
    _drive(monkeypatch, {INBOX_ID: []})
    _meta(monkeypatch, {"ID-OLD": {"name": "A사", "parents": ["SOMEWHERE-ELSE"]}})
    assert _err(service.open_url, "A", rules).code == "folder_unavailable"


@pytest.mark.parametrize(
    ("code", "status", "err"),
    [
        (401, 409, "google_login_required"),
        (403, 409, "drive_permission_denied"),
        (500, 502, "google_error"),
    ],
)
def test_list_error_follows_drive_status(rules, monkeypatch, code, status, err):
    """목록 읽기 오류는 드라이브 응답 상태로만 나눈다(12/09): 401 로그인 · 403 권한 · 그 밖 드라이브 오류. ID는 문구에 없음."""

    def fail(folder_id, h):
        req = httpx.Request("GET", "https://example.invalid/drive")
        raise httpx.HTTPStatusError("x", request=req, response=httpx.Response(code, request=req))

    monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})
    monkeypatch.setattr(service.drive, "list_children", fail)
    e = _err(service.auto_folder, "A", rules)
    assert (e.status, e.code) == (status, err)
    _no_secret(e.message)


def _link_saved(sid, fid, label):
    from app.a4_settings.drive_folders import store

    data = store.load()
    data["folders"][sid] = {"folder_id": fid, "label": label, "saved_at": "2026-12-09T00:00:00"}
    store.save(data)


@pytest.mark.parametrize(
    ("folders", "want"),
    [
        ([("A사", "x1")], ("connected", "A사", "x1")),
        ([("A기업", "x2")], ("connected", "A기업", "x2")),
        ([("A", "x3")], ("connected", "A", "x3")),
        ([("A사", "x1"), ("A사", "x9")], ("ambiguous", "A사")),
        ([("B사", "b")], ("not_found", "A사·A기업·A")),
    ],
)
def test_pick_folder_search_order_without_drive_calls(rules, monkeypatch, folders, want):
    calls = _drive(monkeypatch, {})
    items = [_folder(n, i) for n, i in folders]
    assert service.pick_folder("A", items, rules) == want
    assert calls == []  # 드라이브를 더 부르지 않음
    from app.a4_settings.drive_folders import store

    assert "A" not in store.load()["folders"]  # 저장하지 않음


def test_pick_folder_prefers_saved_link(rules, monkeypatch):
    _link_saved("A", "x2", "A기업")
    items = [_folder("A사", "x1"), _folder("A기업", "x2")]
    assert service.pick_folder("A", items, rules) == ("connected", "A기업", "x2")
    # 12/11: 저장된 폴더 이름이 바뀌어도 같은 ID가 목록에 있으면 그 폴더(이름 맞추기는 새로 찾을 때만)
    items = [_folder("A사", "x1"), _folder("다른 이름", "x2")]
    assert service.pick_folder("A", items, rules) == ("connected", "다른 이름", "x2")
    # 저장된 폴더가 목록에 없으면 새로 찾기
    items = [_folder("A사", "x1")]
    assert service.pick_folder("A", items, rules) == ("connected", "A사", "x1")


# --- 12/11: 입력한 화주명 기준 검색 · 중복 연결 막기 · 자료가 든 폴더 확인 · 재등록 ---
def _write_ok(monkeypatch, on: bool = True):
    """결과물·자료 정리용 write_target이 쓰기 조건을 통과하게(접수 폴더 = 연습 드라이브). on=False면 끈다
    (켠 채로 연결하면 기본 폴더 만들기(POST)가 돌아 이 가짜 드라이브(GET만)와 맞지 않음)."""
    if on:
        monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", INBOX_ID)
    else:
        monkeypatch.delenv("DRIVE_WRITE_FOLDER_ID", raising=False)
    from app.core.config import get_settings

    get_settings.cache_clear()


def test_folder_linked_to_other_active_shipper_is_not_linked_again(rules, monkeypatch):
    """맞는 이름의 폴더가 다른 활성 화주(A)에 연결돼 있으면 taken. 같은 이름 다른 폴더가 하나 더 있으면 그쪽만."""
    sid = shippers.create_shipper("TEST000000003", "가상 상사", rules)["settings"]["shipper_id"]
    data = store.load()
    data["folders"]["A"] = {"folder_id": "ID-SHARED", "label": "A사", "saved_at": "x"}
    store.save(data)
    _drive(monkeypatch, _tree(("가상 상사", "ID-SHARED")))
    out = service.auto_folder(sid, rules)
    assert out["status"] == "taken" and out["label"] == "가상 상사"
    assert service.folder_id_for(sid, rules) is None
    _write_ok(monkeypatch)
    assert _err(service.write_target, sid, {}, rules).code == "shipper_folder_taken"
    _write_ok(monkeypatch, on=False)
    # 같은 이름의 다른 폴더가 생기면 그 폴더만 후보(다른 화주 폴더는 계속 뺀다)
    _drive(monkeypatch, _tree(("가상 상사", "ID-SHARED"), ("가상 상사", "ID-OWN")))
    assert service.auto_folder(sid, rules)["status"] == "connected"
    assert service.folder_id_for(sid, rules) == "ID-OWN"


def test_two_matching_folders_are_not_chosen(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    _drive(monkeypatch, _tree(("C사", "ID-1"), ("C 사", "ID-2")))
    out = service.auto_folder(sid, rules)
    assert out["status"] == "ambiguous" and out["label"] == "C사"
    assert service.folder_id_for(sid, rules) is None


def test_existing_valid_link_keeps_folder_id(rules, monkeypatch):
    """이미 유효한 연결이 있으면 같은 이름 폴더가 새로 생겨도 그 ID 그대로(다시 묻지 않음)."""
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    tree = _tree(("C사", "ID-OLD"))
    tree["ID-OLD"] = [_file("BL.pdf")]
    _drive(monkeypatch, tree)
    service.auto_folder(sid, rules, confirm_token=service.confirm_token_for(sid, "ID-OLD"))
    tree[INBOX_ID].append(_folder("C사", "ID-NEW"))
    out = service.auto_folder(sid, rules)
    assert out["status"] == "connected" and service.folder_id_for(sid, rules) == "ID-OLD"


def test_confirm_token_for_other_folder_does_not_link(rules, monkeypatch):
    """확인한 뒤 폴더가 바뀌면(토큰이 지금 폴더와 다름) 연결하지 않고 다시 묻는다. 찾을 폴더가 없어지면 confirm_changed."""
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    tree = _tree(("C사", "ID-1"))
    tree["ID-1"] = [_file("BL.pdf")]
    _drive(monkeypatch, tree)
    token = service.auto_folder(sid, rules)["confirm_token"]
    tree[INBOX_ID] = [_folder("C사", "ID-2")]
    tree["ID-2"] = [_file("다른 자료.pdf")]
    again = service.auto_folder(sid, rules, confirm_token=token)
    assert again["status"] == "confirm_needed" and again["confirm_token"] != token
    assert service.folder_id_for(sid, rules) is None
    tree[INBOX_ID] = []
    assert _err(service.auto_folder, sid, rules, again["confirm_token"]).code == "confirm_changed"


def test_reregistered_shipper_confirms_old_folder_and_does_not_inherit(rules, monkeypatch):
    """삭제 후 같은 화주명으로 재등록: 예전 자료가 든 폴더는 확인 뒤에만 연결. 새 id, 예전 연결·설정·DB는 잇지 않는다."""
    old = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    tree = _tree(("C사", "ID-C"))
    _drive(monkeypatch, tree)
    assert service.auto_folder(old, rules)["status"] == "connected"  # 빈 폴더 → 바로 연결
    tree["ID-C"] = [_folder("FGLGZ0000001", "ID-BL"), _file("메모.pdf")]
    shippers.delete_shipper(old, rules)
    new = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    assert new != old and service.folder_id_for(new, rules) is None
    asked = service.auto_folder(new, rules)
    assert asked["status"] == "confirm_needed" and asked["reregistered"] is True
    assert asked["items"] == [] and "ID-C" not in json.dumps(asked)
    out = service.auto_folder(new, rules, confirm_token=asked["confirm_token"])
    assert out["status"] == "connected" and service.folder_id_for(new, rules) == "ID-C"
    assert old not in store.load()["folders"]  # 삭제된 화주 연결은 되살리지 않음
    from app.core.storage import work_db

    assert work_db.list_rows(new) == []  # 과거 작업 DB는 잇지 않음


def test_new_shipper_with_empty_folder_is_not_marked_reregistered(rules, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    assert service.reregistered(sid) is False
    _drive(monkeypatch, _tree(("C사", "ID-C")))
    assert service.auto_folder(sid, rules)["status"] == "connected"


def test_every_entry_uses_same_linked_folder_id(rules, monkeypatch):
    """폴더 열기·접수 목록·자료 폴더 정리(write_target)·자료 찾기(pick_folder)가 같은 연결 폴더 ID를 쓴다.
    연결(확인) 전에는 pick_folder도 자료가 든 폴더를 고르지 않는다."""
    sid = shippers.create_shipper("TEST000000003", "C사", rules)["settings"]["shipper_id"]
    tree = _tree(("C사", "ID-C"), ("K사", "ID-ALIAS"))  # 내부 가명 폴더가 있어도 쓰지 않음
    tree["ID-C"] = [_file("BL.pdf")]
    _drive(monkeypatch, tree)
    _meta(monkeypatch, {"ID-C": {"name": "C사"}})
    _write_ok(monkeypatch)
    assert service.pick_folder(sid, tree[INBOX_ID], rules)[0] == "confirm_needed"
    assert _err(service.write_target, sid, {}, rules).code == "shipper_folder_unconfirmed"
    assert _err(service.open_url, sid, rules).code == "folder_not_linked"
    _write_ok(monkeypatch, on=False)
    token = service.auto_folder(sid, rules)["confirm_token"]
    assert service.auto_folder(sid, rules, confirm_token=token)["status"] == "connected"
    assert service.folder_id_for(sid, rules) == "ID-C"
    assert service.open_url(sid, rules)["url"].endswith("/ID-C")
    _write_ok(monkeypatch)
    assert service.write_target(sid, {}, rules) == ("ID-C", "C사")
    assert service.pick_folder(sid, tree[INBOX_ID], rules) == ("connected", "C사", "ID-C")


def test_base_shippers_keep_existing_links(rules, monkeypatch):
    """A·B(화주명 없는 기본 화주)는 예전 가명 기준과 저장된 연결 그대로."""
    data = store.load()
    data["folders"]["A"] = {"folder_id": "ID-AG", "label": "A기업", "saved_at": "x"}
    store.save(data)
    _drive(monkeypatch, _tree(("A기업", "ID-AG"), ("A사", "ID-AS"), ("B사", "ID-BS")))
    assert service.auto_folder("A", rules)["label"] == "A기업"
    assert service.folder_id_for("A", rules) == "ID-AG"
    assert service.auto_folder("B", rules)["status"] == "connected"
    assert service.folder_id_for("B", rules) == "ID-BS"
