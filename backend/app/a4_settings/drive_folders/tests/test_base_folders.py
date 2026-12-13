"""신규 화주 드라이브 준비(12/09 기본 폴더 → 12/11 등록 때 준비) — 가짜 드라이브·임시 DATA_DIR만. 실제 드라이브·토큰 안 씀.

- 준비 시점: 화주 등록 직후 한 번(prepare_drive) + [다시 시도]. 목록을 열 때([다시 불러오기] 포함)는 만들지 않는다.
  예외: 담당자가 [이 폴더 연결]로 확인한 그 요청에서만 이어서 기본 폴더를 준비한다.
- 접수 폴더 아래 '입력한 화주명' 폴더가 없으면 하나 만들고 연결, 그 안에 기본 폴더 4개 중 없는 것만 만든다.
  있는 폴더는 다시 쓰고(띄어쓰기만 다른 '처리 완료'도 같은 폴더), 다시 읽어 모두 있을 때만 ready.
- 자료가 든 폴더·다른 화주 폴더·같은 이름 여러 개는 만들지도 고르지도 않는다(확인·안내).
- 기본 화주(A사·B사)·읽기 전용 드라이브에서는 만들지 않는다. 로그인·권한·통신 오류면 failed(등록은 그대로 성공).
"""

import json

import httpx
import pytest
from fastapi.testclient import TestClient

from app.a4_settings.drive_folders import service, store
from app.a4_settings.drive_folders.tests.test_drive_folders import (  # noqa: F401 — 픽스처 재사용
    INBOX_ID,
    _file,
    _folder,
    _standard_tree,
)
from app.a4_settings.drive_folders.tests.test_drive_folders import (  # noqa: F401 — 픽스처 'rules'
    rules as _rules_fixture,
)
from app.a4_settings.shippers import service as shippers

BASE = list(service.BASE_FOLDERS)


@pytest.fixture()
def rules(_rules_fixture):  # noqa: F811 — 가져온 픽스처를 이름만 바꿔 씀
    """test_drive_folders의 임시 규칙 폴더·DATA_DIR 픽스처를 그대로 쓴다."""
    return _rules_fixture


C_ID = "SECRET-FOLDER-ID-C"


@pytest.fixture()
def practice(monkeypatch):
    """접수 폴더 = 쓰기용 연습 드라이브(실제 연습 환경과 같은 설정)."""
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", INBOX_ID)
    from app.core.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class FakeDrive:
    """목록 + 폴더 한 개 정보(GET) + 폴더 만들기(POST)만. 만들면 나무에 추가한다.
    fail_post: 상태 코드 또는 예외. lost_post: 드라이브에는 만들어졌지만 응답을 못 받음(시간 초과)."""

    def __init__(self, monkeypatch, tree):
        self.tree, self.posts, self.fail_post, self.lost_post, self.lists = tree, [], None, False, 0
        monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})
        monkeypatch.setattr(service.drive, "list_children", self.list)
        monkeypatch.setattr(service.drive, "google_request", self.request)

    def list(self, folder_id, h):
        self.lists += 1
        return list(self.tree.get(folder_id, []))

    def _meta(self, fid):
        for parent, kids in self.tree.items():
            for c in kids:
                if c.get("id") == fid:
                    return {**c, "trashed": False, "parents": [parent]}
        return None

    def request(self, method, url, **kw):
        if method == "GET":  # 폴더 한 개 정보(저장된 연결 확인·[폴더 열기])
            meta = self._meta(url.rsplit("/", 1)[-1])
            return httpx.Response(200, json=meta) if meta else httpx.Response(404, json={})
        assert method == "POST" and url == service.drive.API, "만들기 말고 다른 변경 요청"
        body = kw["json"]
        assert body["mimeType"] == service.drive.FOLDER_MIME and len(body["parents"]) == 1
        if isinstance(self.fail_post, Exception):
            raise self.fail_post
        if self.fail_post:
            return httpx.Response(self.fail_post, json={})
        fid = f"new-{len(self.posts)}"
        self.posts.append((body["parents"][0], body["name"]))
        self.tree.setdefault(body["parents"][0], []).append(_folder(body["name"], fid))
        if self.lost_post:
            self.lost_post = False
            raise httpx.ReadTimeout("lost")
        return httpx.Response(200, json={"id": fid})


def _register(rules_dir, name="D사", code="TEST000000004"):
    return shippers.create_shipper(code, name, rules_dir)["settings"]["shipper_id"]


def _new_c(rules_dir, folder_kids, link=True):
    """신규 화주 'C사' + 그 이름의 드라이브 폴더. link=True면 이미 연결된 상태로 둔다."""
    sid = _register(rules_dir, "C사", "TEST000000003")
    tree = _standard_tree()
    tree[INBOX_ID].append(_folder("C사", C_ID))
    tree[C_ID] = list(folder_kids)
    if link:
        data = store.load()
        data["folders"][sid] = {
            "folder_id": C_ID,
            "label": "C사",
            "saved_at": "2026-12-11T00:00:00",
        }
        store.save(data)
    return sid, tree


def _names(tree, fid):
    return sorted(c["name"] for c in tree.get(fid, []))


def _inbox_named(tree, name):
    return [c for c in tree[INBOX_ID] if service.name_key(c["name"]) == service.name_key(name)]


# ── 신규 등록: 폴더가 없으면 화주명 폴더 + 기본 폴더 4개 ──
def test_new_shipper_gets_entered_name_folder_and_four_base_folders(rules, practice, monkeypatch):
    sid = _register(rules)
    tree = _standard_tree()
    fake = FakeDrive(monkeypatch, tree)
    out = service.prepare_drive(sid, rules)
    assert out == {
        "state": "ready",
        "reason": "",
        "label": "D사",
        "folder_created": True,
        "created": BASE,
    }
    made = _inbox_named(tree, "D사")
    assert len(made) == 1  # 내부 가명(D 등)이 아니라 입력한 화주명으로 하나만
    assert fake.posts[0] == (INBOX_ID, "D사")
    assert [p for p, _ in fake.posts[1:]] == [made[0]["id"]] * 4
    assert service.folder_id_for(sid, rules) == made[0]["id"]  # 바로 사용
    assert service.setup_status(sid, rules)["state"] == "ready"
    assert "선적서류" in BASE and len(BASE) == 4
    # 다시 시도해도 중복 없음
    again = service.prepare_drive(sid, rules)
    assert again["state"] == "ready" and again["created"] == [] and not again["folder_created"]
    assert len(fake.posts) == 5 and len(_inbox_named(tree, "D사")) == 1


def test_list_never_creates(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [])  # 연결됐지만 아직 준비 안 됨
    fake = FakeDrive(monkeypatch, tree)
    for _ in range(3):
        out = service.auto_folder(sid, rules)
        assert out["status"] == "connected"
    assert fake.posts == []
    assert out["base_folders"]["state"] is None
    assert out["setup"] == {"state": None, "reason": "", "at": None, "can_prepare": True}
    # 폴더가 아직 없는 신규 화주도 목록을 열어 만들지 않는다
    sid2 = _register(rules, "E사", "TEST000000005")
    out2 = service.auto_folder(sid2, rules)
    assert out2["status"] == "not_found" and fake.posts == []
    assert out2["setup"]["can_prepare"] is True


def test_existing_empty_folder_is_reused_not_duplicated(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [], link=False)
    fake = FakeDrive(monkeypatch, tree)
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "ready" and out["folder_created"] is False
    assert len(_inbox_named(tree, "C사")) == 1
    assert service.folder_id_for(sid, rules) == C_ID
    assert [p for p, _ in fake.posts] == [C_ID] * 4


def test_only_missing_folders_created_space_variant_reused(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [_folder(BASE[1], "c-docs"), _folder("처리 완료", "c-done")])
    fake = FakeDrive(monkeypatch, tree)
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "ready" and out["created"] == ["선적서류", "결과물"]
    assert sorted(fake.posts) == sorted([(C_ID, "선적서류"), (C_ID, "결과물")])
    assert "처리완료" not in _names(tree, C_ID)  # '처리 완료'를 쓰고 새로 만들지 않음


def test_existing_folder_with_data_needs_confirmation(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [_folder("BL-TEST-001", "bl1")], link=False)
    fake = FakeDrive(monkeypatch, tree)
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "confirm_needed" and fake.posts == []
    assert service.folder_id_for(sid, rules) is None  # 확인 전에는 연결하지 않음
    assert service.setup_status(sid, rules)["reason"] == "confirm_needed"
    # 목록: 확인 요청만(만들지 않음) → [이 폴더 연결]에서 연결 + 없는 기본 폴더만 준비
    asked = service.auto_folder(sid, rules)
    assert asked["status"] == "confirm_needed" and fake.posts == []
    done = service.auto_folder(sid, rules, confirm_token=asked["confirm_token"])
    assert done["status"] == "connected" and done["base_folders"]["state"] == "ready"
    assert [p for p, _ in fake.posts] == [C_ID] * 4
    assert _names(tree, C_ID) == sorted([*BASE, "BL-TEST-001"])  # 기존 자료 그대로
    assert service.setup_status(sid, rules)["state"] == "ready"


def test_reregistered_shipper_with_data_needs_confirmation(rules, practice, monkeypatch):
    old = _register(rules, "C사", "TEST000000003")
    shippers.delete_shipper(old, rules)
    sid = _register(rules, "C사", "TEST000000006")
    tree = _standard_tree()
    tree[INBOX_ID].append(_folder("C사", C_ID))
    tree[C_ID] = [_folder(BASE[0], "ship"), _folder("BL-OLD", "old")]
    tree["ship"] = [_file("CI.pdf")]
    fake = FakeDrive(monkeypatch, tree)
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "confirm_needed" and fake.posts == []
    assert service.auto_folder(sid, rules)["reregistered"] is True


def test_taken_and_ambiguous_are_not_linked_or_created(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [], link=False)
    tree[INBOX_ID].append(_folder("C 사", "c-dup"))  # 같은 이름(띄어쓰기만 다름)이 여러 개
    fake = FakeDrive(monkeypatch, tree)
    assert service.prepare_drive(sid, rules)["state"] == "ambiguous" and fake.posts == []
    # 하나만 남았는데 그 폴더가 다른 활성 화주(A)에 연결돼 있음 → taken, 만들지도 연결하지도 않음
    tree[INBOX_ID] = [c for c in tree[INBOX_ID] if c["id"] != "c-dup"]
    data = store.load()
    data["folders"]["A"] = {"folder_id": C_ID, "label": "A사", "saved_at": "x"}
    store.save(data)
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "taken" and fake.posts == []
    assert service.folder_id_for(sid, rules) is None


def test_base_shippers_never_touched(rules, practice, monkeypatch):
    fake = FakeDrive(monkeypatch, _standard_tree())
    assert service.prepare_drive("A", rules)["state"] == "not_applicable"
    assert service.prepare_drive("B", rules)["state"] == "not_applicable"
    out = service.auto_folder("A", rules)
    assert out["base_folders"]["state"] == "not_applicable" and out["setup"] is None
    assert fake.posts == []


def test_read_only_drive_does_not_create(rules, monkeypatch):
    sid = _register(rules)  # DRIVE_WRITE_FOLDER_ID 없음
    fake = FakeDrive(monkeypatch, _standard_tree())
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "failed" and out["reason"] == "read_only_drive" and fake.posts == []


def test_login_missing_is_failed(rules, practice, monkeypatch):
    sid = _register(rules)
    monkeypatch.setattr(service.google_auth, "headers", lambda: None)
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "failed" and out["reason"] == "google_login_required"
    assert service.setup_status(sid, rules)["state"] == "failed"


@pytest.mark.parametrize(
    ("fail", "reason"),
    [
        (401, "google_login_required"),
        (403, "drive_permission_denied"),
        (500, "google_error"),
        (httpx.ConnectError("offline"), "google_error"),
    ],
)
def test_errors_are_failed_then_retry_without_duplicates(
    rules, practice, monkeypatch, fail, reason
):
    sid = _register(rules)
    tree = _standard_tree()
    fake = FakeDrive(monkeypatch, tree)
    fake.fail_post = fail
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "failed" and out["reason"] == reason
    assert service.setup_status(sid, rules) == {
        "state": "failed",
        "reason": reason,
        "at": service.setup_status(sid, rules)["at"],
        "can_prepare": True,
    }
    assert service.folder_id_for(sid, rules) is None
    fake.fail_post = None
    assert service.prepare_drive(sid, rules)["state"] == "ready"
    assert len(_inbox_named(tree, "D사")) == 1 and len(fake.posts) == 5


def test_partial_failure_then_retry_continues(rules, practice, monkeypatch):
    sid = _register(rules)
    tree = _standard_tree()
    fake = FakeDrive(monkeypatch, tree)
    real = fake.request

    def third_fails(method, url, **kw):
        if method == "POST" and len(fake.posts) == 2:  # 화주 폴더 + 기본 폴더 1개 뒤 권한 오류
            return httpx.Response(403, json={})
        return real(method, url, **kw)

    monkeypatch.setattr(service.drive, "google_request", third_fails)
    out = service.prepare_drive(sid, rules)
    assert out == {
        "state": "failed",
        "reason": "drive_permission_denied",
        "label": "D사",
        "folder_created": True,
        "created": [BASE[0]],
    }
    assert service.folder_id_for(sid, rules)  # 화주 폴더 연결은 남는다
    monkeypatch.setattr(service.drive, "google_request", real)
    again = service.prepare_drive(sid, rules)
    assert (
        again["state"] == "ready" and again["created"] == BASE[1:] and not again["folder_created"]
    )
    assert len(_inbox_named(tree, "D사")) == 1 and len(fake.posts) == 5


def test_lost_response_retry_finds_created_folder(rules, practice, monkeypatch):
    sid = _register(rules)
    tree = _standard_tree()
    fake = FakeDrive(monkeypatch, tree)
    fake.lost_post = True  # 화주 폴더는 만들어졌는데 응답을 못 받음
    assert service.prepare_drive(sid, rules)["state"] == "failed"
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "ready" and out["folder_created"] is False
    assert len(_inbox_named(tree, "D사")) == 1  # 새로 만들지 않고 그 폴더를 연결


def test_same_folder_id_everywhere_after_setup(rules, practice, monkeypatch):
    sid = _register(rules)
    tree = _standard_tree()
    FakeDrive(monkeypatch, tree)
    assert service.prepare_drive(sid, rules)["state"] == "ready"
    fid = service.folder_id_for(sid, rules)
    h = {"Authorization": "Bearer x"}
    assert service.write_target(sid, h, rules)[0] == fid  # 처리완료 이동·결과물 저장
    assert service.pick_folder(sid, tree[INBOX_ID], rules)[2] == fid  # 자료 찾기(a3)
    assert service.open_url(sid, rules)["url"].endswith(fid)  # [폴더 열기]
    done = service.base_child(sid, "처리완료", h, rules)
    assert done in {c["id"] for c in tree[fid]}  # 처리완료도 그 폴더 안(새로 만들지 않음)


def test_delete_clears_setup_record(rules, practice, monkeypatch):
    sid = _register(rules)
    FakeDrive(monkeypatch, _standard_tree())
    service.prepare_drive(sid, rules)
    shippers.delete_shipper(sid, rules)
    data = store.load()
    assert sid not in data["folders"] and sid not in data.get(service.SETUP_KEY, {})


def test_api_register_runs_setup_and_reports_failure(rules, practice, monkeypatch):
    from app.main import app

    tree = _standard_tree()
    fake = FakeDrive(monkeypatch, tree)
    monkeypatch.setattr(service, "RULES_DIR", rules)
    monkeypatch.setattr(shippers, "RULES_DIR", rules)
    c = TestClient(app)
    # 드라이브 오류여도 등록은 성공, drive_setup에 이유만
    fake.fail_post = 403
    r = c.post(
        "/api/settings/shippers", json={"customs_code": "TEST000000004", "shipper_name": "D사"}
    )
    assert r.status_code == 200, r.text
    sid = r.json()["settings"]["shipper_id"]
    assert r.json()["drive_setup"]["state"] == "failed"
    assert r.json()["drive_setup"]["reason"] == "drive_permission_denied"
    # 목록 조회: 만들지 않고 실패 기록만 보인다
    listed = c.get(f"/api/settings/shippers/{sid}/drive-folder").json()
    assert listed["status"] == "not_found" and listed["setup"]["state"] == "failed"
    assert fake.posts == []
    # [다시 시도]: 같은 함수로 이어서 준비, 두 번 눌러도 중복 없음
    fake.fail_post = None
    r = c.post(f"/api/settings/shippers/{sid}/drive-folder/base-folders")
    assert r.status_code == 200 and r.json()["state"] == "ready", r.text
    r2 = c.post(f"/api/settings/shippers/{sid}/drive-folder/base-folders")
    assert r2.json()["state"] == "ready" and r2.json()["created"] == []
    assert len(_inbox_named(tree, "D사")) == 1 and len(fake.posts) == 5
    listed = c.get(f"/api/settings/shippers/{sid}/drive-folder").json()
    assert listed["status"] == "connected" and listed["setup"]["state"] == "ready"
    for body in (r.text, r2.text, json.dumps(listed, ensure_ascii=False)):
        assert "new-" not in body and INBOX_ID not in body and "SECRET" not in body
    assert c.post("/api/settings/shippers/NOPE/drive-folder/base-folders").status_code == 404


def test_api_register_success(rules, practice, monkeypatch):
    from app.main import app

    tree = _standard_tree()
    FakeDrive(monkeypatch, tree)
    monkeypatch.setattr(service, "RULES_DIR", rules)
    monkeypatch.setattr(shippers, "RULES_DIR", rules)
    r = TestClient(app).post(
        "/api/settings/shippers", json={"customs_code": "TEST000000004", "shipper_name": "D사"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["drive_setup"] == {
        "state": "ready",
        "reason": "",
        "label": "D사",
        "folder_created": True,
        "created": BASE,
    }


def test_new_folder_found_after_search_lag(rules, practice, monkeypatch):
    """12/12 HS: 드라이브 검색이 방금 만든 폴더를 늦게 보여 줘 '확인 필요'가 뜨던 문제 — 잠깐 기다렸다 다시 찾는다(다시 만들지 않음)."""
    sid = _register(rules)
    tree = _standard_tree()
    fake = FakeDrive(monkeypatch, tree)
    real = service.resolve
    calls = {"n": 0}

    def lagging(*a, **k):
        calls["n"] += 1
        if calls["n"] == 2:  # 만든 직후 첫 검색만 못 찾음
            return (service.NOT_FOUND, "D사")
        return real(*a, **k)

    monkeypatch.setattr(service, "resolve", lagging)
    monkeypatch.setattr(service.time, "sleep", lambda s: None)
    out = service.prepare_drive(sid, rules)
    assert out["state"] == "ready" and out["folder_created"] is True
    assert len(_inbox_named(tree, "D사")) == 1  # 폴더는 한 번만 만든다
    assert fake is not None
