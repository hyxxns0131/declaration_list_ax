"""처리완료 이동(12/09) — 연결된 화주 폴더 안 '처리완료'. 가짜 드라이브·임시 DATA_DIR만(실제 드라이브·토큰 안 씀).

판정 조건(자료 추가 필요 칸 없음)은 그대로이고, 결과물(검역이력 시트) 저장이 실패하면 옮기지 않는다.
재시도해도 두 번 옮기거나 지우지 않는다. 화주 폴더 없음·겹침·권한 오류면 다른 곳으로 옮기지 않는다.
"""

from types import SimpleNamespace

import httpx
import pytest

from app.a1_history.archive import service as archive
from app.a1_history.rows import service as rows_service
from app.a4_settings.drive_folders import store
from app.core.storage import drive

ROOT = "ROOT"  # 접수 폴더 = 쓰기용 연습 드라이브
FOLDER = drive.FOLDER_MIME
LABEL = "BLTEST001 RC-100 외"


def _f(name, fid):
    return {"id": fid, "name": name, "mimeType": FOLDER}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("GOOGLE_TOKEN_FILE", str(tmp_path / "no-token.json"))
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", ROOT)
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", ROOT)
    monkeypatch.setenv("DRIVE_NEW_NAME_PREFIX", "(AX 연습용) ")
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    (tmp_path / "data").mkdir()
    local_db.migrate()
    yield
    get_settings.cache_clear()


class FakeDrive:
    """폴더 나무(부모 → 자식). 목록·만들기(POST)·부모 바꾸기(PATCH)만. 지우기 요청이 오면 실패."""

    def __init__(self, monkeypatch, tree):
        self.tree, self.patches, self.posts = tree, [], []
        self.fail_patch = None
        monkeypatch.setattr(drive, "list_children", lambda fid, h: list(self.tree.get(fid, [])))
        monkeypatch.setattr(drive, "google_request", self.request)

    def request(self, method, url, **kw):
        if method == "GET":
            return httpx.Response(404, json={})
        if method == "POST":
            body = kw["json"]
            fid = f"made-{len(self.posts)}"
            self.posts.append((body["parents"][0], body["name"]))
            self.tree.setdefault(body["parents"][0], []).append(_f(body["name"], fid))
            return httpx.Response(200, json={"id": fid})
        assert method == "PATCH", f"허용하지 않는 요청 {method}"
        if self.fail_patch:
            return httpx.Response(self.fail_patch, json={})
        fid = url.rsplit("/", 1)[-1]
        add, remove = kw["params"]["addParents"], kw["params"]["removeParents"]
        item = next(c for c in self.tree[remove] if c["id"] == fid)
        self.tree[remove] = [c for c in self.tree[remove] if c["id"] != fid]
        self.tree.setdefault(add, []).append(item)
        self.patches.append((fid, add, remove))
        return httpx.Response(200, json={"id": fid, "parents": [add]})

    def names(self, fid):
        return sorted(c["name"] for c in self.tree.get(fid, []))


def _link(sid, fid, label):
    data = store.load()
    data["folders"][sid] = {"folder_id": fid, "label": label, "saved_at": "2026-12-09T00:00:00"}
    store.save(data)


def _tree_a(done_name="처리완료"):
    """A사(연결) 안: 선적 건 폴더·처리완료. 쓰기 드라이브 바로 아래: 프로그램 업로드 폴더 '(AX 연습용) A'."""
    return {
        ROOT: [_f("A사", "a"), _f("B사", "b"), _f("(AX 연습용) A", "upA")],
        "a": [
            _f("결과물", "a-res"),
            _f(done_name, "a-done"),
            _f("현품사진 및 한글표시 사항", "a-docs"),
        ],
        "upA": [_f(LABEL, "ship1")],
        "a-done": [],
    }


H = {"Authorization": "Bearer x"}


def test_moves_program_upload_into_linked_done(env, monkeypatch):
    fake = FakeDrive(monkeypatch, _tree_a())
    out = archive.move_done("A", LABEL, H)
    assert out == {"status": "moved", "reason": ""}
    assert fake.names("a-done") == [LABEL] and fake.names("upA") == []
    assert fake.posts == []  # 처리완료가 있으니 만들지 않음, 공용 '처리완료/A'도 안 만듦
    # 재시도: 이미 옮겨졌으면 already, 다시 옮기지 않음
    assert archive.move_done("A", LABEL, H)["status"] == "already" and len(fake.patches) == 1


def test_existing_spaced_done_folder_reused(env, monkeypatch):
    fake = FakeDrive(monkeypatch, _tree_a("처리 완료"))
    assert archive.move_done("A", LABEL, H)["status"] == "moved"
    assert fake.names("a-done") == [LABEL] and fake.posts == []


def test_shipment_folder_inside_linked_folder(env, monkeypatch):
    tree = _tree_a()
    tree["upA"] = []
    tree["a"].append(_f(LABEL, "ship-in-a"))
    fake = FakeDrive(monkeypatch, tree)
    assert archive.move_done("A", LABEL, H)["status"] == "moved"
    assert fake.patches == [("ship-in-a", "a-done", "a")]


def test_linked_gieop_used_not_separate_sa(env, monkeypatch):
    """C기업에 연결된 화주: C기업/처리완료로, 따로 있는 C사 폴더는 쓰지 않는다. 처리완료가 없으면 C기업 안에 만든다."""
    from app.a4_settings.shippers import service as shippers

    sid = shippers.create_shipper("TEST000000003", "C")["settings"]["shipper_id"]
    tree = {
        ROOT: [_f("C기업", "cg"), _f("C사", "cs"), _f(f"(AX 연습용) {sid}", "upC")],
        "cg": [],
        "cs": [_f("처리완료", "cs-done")],
        "upC": [_f(LABEL, "shipC")],
    }
    fake = FakeDrive(monkeypatch, tree)
    _link(sid, "cg", "C기업")
    assert archive.move_done(sid, LABEL, H)["status"] == "moved"
    assert fake.posts == [("cg", "처리완료")] and fake.names("cs-done") == []
    made = next(c["id"] for c in tree["cg"] if c["name"] == "처리완료")
    assert fake.names(made) == [LABEL]


def test_conflict_when_same_name_already_in_done(env, monkeypatch):
    tree = _tree_a()
    tree["a-done"] = [_f(LABEL, "old")]
    fake = FakeDrive(monkeypatch, tree)
    assert archive.move_done("A", LABEL, H)["status"] == "conflict" and fake.patches == []
    assert fake.names("upA") == [LABEL]  # 그대로 둠(유실 없음)


def test_missing_and_ambiguous_sources(env, monkeypatch):
    tree = _tree_a()
    tree["upA"] = []
    fake = FakeDrive(monkeypatch, tree)
    assert archive.move_done("A", LABEL, H)["status"] == "missing"
    tree["upA"] = [_f(LABEL, "s1")]
    tree["a"].append(_f(LABEL, "s2"))
    assert archive.move_done("A", LABEL, H)["status"] == "ambiguous" and fake.patches == []


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        (lambda t: t.update({ROOT: [_f("B사", "b")]}), "shipper_folder_missing"),
        (lambda t: t[ROOT].append(_f("A사", "a2")), "shipper_folder_ambiguous"),
        (lambda t: t["a"].append(_f("처리 완료", "a-done2")), "base_folder_ambiguous"),
    ],
)
def test_folder_problems_do_not_move_elsewhere(env, monkeypatch, change, reason):
    tree = _tree_a()
    change(tree)
    fake = FakeDrive(monkeypatch, tree)
    out = archive.move_done("A", LABEL, H)
    assert out == {"status": "error", "reason": reason}
    assert fake.patches == [] and fake.posts == []


@pytest.mark.parametrize(
    ("code", "reason"),
    [(401, "google_login_required"), (403, "drive_permission_denied"), (500, "google_error")],
)
def test_move_errors_keep_source(env, monkeypatch, code, reason):
    fake = FakeDrive(monkeypatch, _tree_a())
    fake.fail_patch = code
    assert archive.move_done("A", LABEL, H) == {"status": "error", "reason": reason}
    assert fake.names("upA") == [LABEL] and fake.names("a-done") == []
    fake.fail_patch = None  # 재시도
    assert archive.move_done("A", LABEL, H)["status"] == "moved"


def test_read_only_drive_does_nothing(env, monkeypatch):
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "OTHER")
    from app.core.config import get_settings

    get_settings.cache_clear()
    fake = FakeDrive(monkeypatch, _tree_a())
    assert archive.move_done("A", LABEL, H) == {"status": "error", "reason": "read_only_drive"}
    assert fake.patches == [] and fake.posts == []


# ---- archive_ready: 판정 조건 그대로 + 결과물 저장 먼저 ----
def _row(bl, need=False, model="RC-100"):
    cell = SimpleNamespace(flag="need_input" if need else "ok")
    return SimpleNamespace(shipment_key=bl, cells={"x": cell}, model=model, is_part=False)


@pytest.fixture()
def ready_env(env, monkeypatch):
    rows = [_row("BLTEST001"), _row("BLTEST002", need=True)]
    monkeypatch.setattr(rows_service.work_db, "list_rows", lambda sid: rows)
    monkeypatch.setattr(rows_service.drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(rows_service.drive, "write_status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(rows_service.google_auth, "headers", lambda: H)
    saved = []
    from app.a3_judge.history_sheet import service as history_sheet

    monkeypatch.setattr(history_sheet, "sync", lambda sid: saved.append(sid) or {"ok": True})
    return saved


def test_archive_moves_only_ready_after_result_saved(ready_env, monkeypatch):
    tree = _tree_a()
    tree["upA"].append(_f("BLTEST002 RC-100 외", "ship2"))
    fake = FakeDrive(monkeypatch, tree)
    out = rows_service.archive_ready("A")
    assert out["ready"] == ["BLTEST001"] and out["moved"] == ["BLTEST001"]
    assert ready_env == ["A"] and out["blocked"] == ""
    assert fake.names("upA") == ["BLTEST002 RC-100 외"]  # 자료 추가 필요가 남은 건은 그대로
    again = rows_service.archive_ready("A")  # 재시도
    assert again["moved"] == [] and again["already"] == ["BLTEST001"] and len(fake.patches) == 1


@pytest.mark.parametrize("fail", ["not_ok", "raise"])
def test_archive_blocked_when_result_save_fails(ready_env, monkeypatch, fail):
    from app.a3_judge.history_sheet import service as history_sheet
    from app.core.errors import AppError

    def bad(sid):
        if fail == "raise":
            raise AppError("google_error", "x", 502)
        return {"ok": False, "reason": "구글 로그인 필요"}

    monkeypatch.setattr(history_sheet, "sync", bad)
    fake = FakeDrive(monkeypatch, _tree_a())
    out = rows_service.archive_ready("A")
    assert out["moved"] == [] and out["blocked"].startswith("결과물(검역이력 시트) 저장 실패")
    assert fake.patches == [] and fake.names("upA") == [LABEL]


def test_archive_reports_skipped_reason(ready_env, monkeypatch):
    tree = _tree_a()
    tree[ROOT].append(_f("A사", "a2"))  # 화주 폴더 이름 겹침
    fake = FakeDrive(monkeypatch, tree)
    out = rows_service.archive_ready("A")
    assert out["moved"] == [] and out["skipped"] == [
        {"bl": "BLTEST001", "status": "error", "reason": "shipper_folder_ambiguous"}
    ]
    assert fake.patches == []


def test_program_prefixed_shipment_folder(env, monkeypatch):
    """서류 올리기(drive.upload → folder_path)가 만든 이름 '(AX 연습용) <B/L> <모델> 외'도 찾는다. 재시도는 already."""
    tree = _tree_a()
    tree["upA"] = [_f(f"(AX 연습용) {LABEL}", "ship-pre")]
    fake = FakeDrive(monkeypatch, tree)
    assert archive.move_done("A", LABEL, H)["status"] == "moved"
    assert fake.names("a-done") == [f"(AX 연습용) {LABEL}"]
    assert archive.move_done("A", LABEL, H)["status"] == "already" and len(fake.patches) == 1
