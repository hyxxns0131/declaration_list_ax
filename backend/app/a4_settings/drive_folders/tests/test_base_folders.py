"""신규 화주 기본 폴더 준비(12/09) — 가짜 드라이브·임시 DATA_DIR만. 실제 드라이브·토큰 안 씀.

- 준비 시점: 처음 연결(또는 다른 폴더로 바뀜) 뒤 한 번. 준비된 뒤에는 목록을 열어도 만들지 않는다.
- 없는 폴더만 만들고(띄어쓰기만 다른 '처리 완료'는 있는 것으로 봄), 다시 읽어 세 폴더가 모두 있을 때만 ready.
- 기본 화주(A사·B사)·읽기 전용 드라이브에서는 만들지 않는다. 로그인·권한·통신 오류면 failed(준비됨 아님).
"""

import json
from datetime import datetime, timedelta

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
    """접수 폴더 = 쓰기용 연습 드라이브(실제 C사 연습 환경과 같은 설정)."""
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", INBOX_ID)
    from app.core.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


class FakeDrive:
    """목록 + 폴더 만들기(POST)만. 만들면 나무에 추가한다. fail_post: 상태 코드 또는 예외."""

    def __init__(self, monkeypatch, tree):
        self.tree, self.posts, self.fail_post, self.lists = tree, [], None, 0
        monkeypatch.setattr(service.google_auth, "headers", lambda: {"Authorization": "Bearer x"})
        monkeypatch.setattr(service.drive, "list_children", self.list)
        monkeypatch.setattr(service.drive, "google_request", self.request)

    def list(self, folder_id, h):
        self.lists += 1
        return list(self.tree.get(folder_id, []))

    def request(self, method, url, **kw):
        if method == "GET":  # 저장된 연결 확인: 없음
            return httpx.Response(404, json={})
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
        return httpx.Response(200, json={"id": fid})


def _new_c(rules_dir, folder_kids):
    sid = shippers.create_shipper("TEST000000003", "C", rules_dir)["settings"]["shipper_id"]
    tree = _standard_tree()
    tree[INBOX_ID].append(_folder("C사", C_ID))
    tree[C_ID] = list(folder_kids)
    return sid, tree


def _names(tree, fid):
    return sorted(c["name"] for c in tree.get(fid, []))


def test_new_shipper_gets_three_base_folders_once(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [_folder("BL-TEST-001", "bl1")])
    fake = FakeDrive(monkeypatch, tree)
    out = service.auto_folder(sid, rules)
    assert out["base_folders"] == {"state": "ready", "created": BASE, "reason": ""}
    assert [p for p, _ in fake.posts] == [C_ID] * 3  # 연결된 화주 폴더 바로 아래에만
    assert _names(tree, C_ID) == sorted([*BASE, "BL-TEST-001"])  # 선적 건 폴더는 그대로
    # 결과물은 드라이브에는 있지만 접수 목록에서는 빠지고, 처리완료는 조회용(done)으로 보인다
    assert out["excluded"] == ["결과물"]
    assert not any(i["name"] == "결과물" for i in out["items"] + out["product_items"])
    assert any(i["name"] == "처리완료" and i["done"] for i in out["items"])
    assert any(i["name"] == "BL-TEST-001" and not i["done"] for i in out["items"])
    assert any(i["name"] == BASE[0] for i in out["product_items"])
    # 다시 열기·다시 불러오기: 만들지 않고 준비 확인도 다시 하지 않는다
    again = service.auto_folder(sid, rules)
    assert again["base_folders"]["state"] == "ready" and len(fake.posts) == 3
    assert _names(tree, C_ID).count("결과물") == 1


def test_only_missing_folders_created_space_variant_reused(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [_folder(BASE[0], "c-docs"), _folder("처리 완료", "c-done")])
    fake = FakeDrive(monkeypatch, tree)
    out = service.auto_folder(sid, rules)
    assert out["base_folders"] == {"state": "ready", "created": ["결과물"], "reason": ""}
    assert fake.posts == [(C_ID, "결과물")]
    assert "처리완료" not in _names(tree, C_ID)  # '처리 완료'를 쓰고 새로 만들지 않음


def test_explicit_retry_is_idempotent(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [])
    fake = FakeDrive(monkeypatch, tree)
    service.auto_folder(sid, rules)
    assert service.prepare_base_folders(sid, rules) == {
        "state": "ready",
        "created": [],
        "reason": "",
    }
    assert len(fake.posts) == 3


def test_base_shippers_never_touched(rules, practice, monkeypatch):
    tree = _standard_tree()
    fake = FakeDrive(monkeypatch, tree)
    out = service.auto_folder("A", rules)
    assert out["base_folders"]["state"] == "not_applicable" and fake.posts == []
    assert (
        service.prepare_base_folders("B", rules)["state"] == "not_applicable" and fake.posts == []
    )


def test_read_only_drive_does_not_create(rules, monkeypatch):
    sid, tree = _new_c(rules, [])  # DRIVE_WRITE_FOLDER_ID 없음
    fake = FakeDrive(monkeypatch, tree)
    out = service.auto_folder(sid, rules)
    assert out["base_folders"] == {"state": "failed", "created": [], "reason": "read_only_drive"}
    assert fake.posts == []


def test_not_linked_before_drive_folder_exists(rules, practice, monkeypatch):
    sid = shippers.create_shipper("TEST000000003", "C", rules)["settings"]["shipper_id"]
    fake = FakeDrive(monkeypatch, _standard_tree())  # C 폴더 없음 → 연결 전
    out = service.auto_folder(sid, rules)
    assert out["status"] == "not_found" and "base_folders" not in out and fake.posts == []
    assert service.prepare_base_folders(sid, rules)["reason"] == "folder_not_linked"


@pytest.mark.parametrize(
    ("fail", "reason"),
    [
        (401, "google_login_required"),
        (403, "drive_permission_denied"),
        (500, "google_error"),
        (httpx.ConnectError("offline"), "google_error"),
    ],
)
def test_errors_are_failed_not_ready_then_retry(rules, practice, monkeypatch, fail, reason):
    sid, tree = _new_c(rules, [])
    fake = FakeDrive(monkeypatch, tree)
    fake.fail_post = fail
    out = service.auto_folder(sid, rules)
    assert out["base_folders"]["state"] == "failed" and out["base_folders"]["reason"] == reason
    assert out["status"] == "connected"  # 목록·연결은 그대로 보인다
    assert store.load()["folders"][sid][service.BASE_KEY]["state"] == "failed"
    # 실패 직후 다시 열면 바로 재시도하지 않음(간격) → 기록된 실패만 보임
    fake.fail_post = None
    assert service.auto_folder(sid, rules)["base_folders"]["state"] == "failed" and fake.posts == []
    # 버튼(직접 다시 준비)은 바로 → 준비됨
    assert service.prepare_base_folders(sid, rules)["state"] == "ready" and len(fake.posts) == 3


def test_auto_retry_after_interval(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [])
    fake = FakeDrive(monkeypatch, tree)
    fake.fail_post = 403
    service.auto_folder(sid, rules)
    data = store.load()
    old = datetime.now() - timedelta(seconds=service.BASE_RETRY_SECONDS + 5)
    data["folders"][sid][service.BASE_KEY]["at"] = old.isoformat(timespec="seconds")
    store.save(data)
    fake.fail_post = None
    assert service.auto_folder(sid, rules)["base_folders"]["state"] == "ready"


def test_partial_failure_reports_created_and_not_ready(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [])
    fake = FakeDrive(monkeypatch, tree)
    real = fake.request

    def second_fails(method, url, **kw):
        if method == "POST" and len(fake.posts) == 1:
            return httpx.Response(403, json={})
        return real(method, url, **kw)

    monkeypatch.setattr(service.drive, "google_request", second_fails)
    out = service.auto_folder(sid, rules)
    assert out["base_folders"] == {
        "state": "failed",
        "created": [BASE[0]],
        "reason": "drive_permission_denied",
    }
    # 다시 준비: 이미 만든 것은 다시 만들지 않음
    monkeypatch.setattr(service.drive, "google_request", real)
    assert service.prepare_base_folders(sid, rules)["created"] == BASE[1:]
    assert sorted(n for _, n in fake.posts) == sorted(BASE)


def test_link_moved_to_other_folder_prepares_again(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [])
    fake = FakeDrive(monkeypatch, tree)
    service.auto_folder(sid, rules)
    # 연결 폴더가 지워지고 C기업 폴더만 남음 → 다시 연결 + 그 폴더에 기본 폴더 준비
    tree[INBOX_ID] = [c for c in tree[INBOX_ID] if c["id"] != C_ID] + [_folder("C기업", "c2")]
    out = service.auto_folder(sid, rules)
    assert out["label"] == "C기업" and out["base_folders"]["created"] == BASE
    assert [p for p, _ in fake.posts] == [C_ID] * 3 + ["c2"] * 3


def test_label_change_same_folder_keeps_ready(rules, practice, monkeypatch):
    sid, tree = _new_c(rules, [])
    fake = FakeDrive(monkeypatch, tree)
    service.auto_folder(sid, rules)
    tree[INBOX_ID] = [c if c["id"] != C_ID else _folder("C기업", C_ID) for c in tree[INBOX_ID]]
    out = service.auto_folder(sid, rules)
    assert (
        out["label"] == "C기업" and out["base_folders"]["state"] == "ready" and len(fake.posts) == 3
    )


def test_api_retry_and_no_ids(rules, practice, monkeypatch):
    from app.main import app

    sid, tree = _new_c(rules, [_file("메모.pdf")])
    fake = FakeDrive(monkeypatch, tree)
    monkeypatch.setattr(service, "RULES_DIR", rules)
    c = TestClient(app)
    # 연결 전: 만들지 않고 이유만
    r = c.post(f"/api/settings/shippers/{sid}/drive-folder/base-folders")
    assert r.json() == {"state": "failed", "created": [], "reason": "folder_not_linked"}
    # 연결 때 자동 준비가 권한 오류로 실패 → 버튼 API로 다시 준비
    fake.fail_post = 403
    assert service.auto_folder(sid, rules)["base_folders"]["state"] == "failed"
    fake.fail_post = None
    r = c.post(f"/api/settings/shippers/{sid}/drive-folder/base-folders")
    assert r.status_code == 200, r.text
    assert r.json() == {"state": "ready", "created": BASE, "reason": ""}
    body = json.dumps(r.json(), ensure_ascii=False)
    assert "SECRET" not in body and INBOX_ID not in body and "new-" not in body
    assert c.post("/api/settings/shippers/NOPE/drive-folder/base-folders").status_code == 404
