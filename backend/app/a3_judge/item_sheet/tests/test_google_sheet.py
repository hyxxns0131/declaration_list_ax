"""품목사항 구글 시트 만들기 — 가짜 구글(네트워크 없음). 이름 형식·폴더·값·막힌 신고건. 가상 화주 A."""

import pytest

from app.a3_judge.item_sheet import google_sheet
from app.a3_judge.item_sheet.tests.test_bulk import _upload_a
from app.a4_settings.drive_folders import service as drive_folders
from app.core.errors import AppError
from app.core.storage import google_auth
from tests.e2e.test_p0_flow import client  # noqa: F401


def _read_only_drive(*a, **k):
    """연결 폴더에 쓸 수 없는 설정(접수 폴더 ≠ 쓰기 드라이브) → 예전 위치 root/<A사>/결과물/."""
    raise AppError("read_only_drive", "x", 409)


class FakeResp:
    def __init__(self, body, code=200):
        self._b, self.status_code = body, code

    def json(self):
        return self._b


@pytest.fixture()
def fake_google(monkeypatch):
    calls = []

    def req(method, url, headers=None, timeout=None, **kw):
        calls.append((method, url, kw))
        if "drive" in url:
            return FakeResp({"id": "SHEET1", "webViewLink": "https://example.invalid/s/SHEET1"})
        return FakeResp({"updatedCells": 1})

    monkeypatch.setattr(google_sheet, "folder_id", lambda: "FOLDER-TEST")
    monkeypatch.setattr(google_sheet, "_shipper_folders", {})
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    monkeypatch.setattr(google_sheet.httpx, "request", req)
    monkeypatch.setattr(
        drive_folders, "base_child", _read_only_drive
    )  # 실제 드라이브를 부르지 않게
    return calls


def test_title_format():
    from datetime import date

    assert google_sheet.sheet_title("A", 1, date(2026, 11, 28)) == "품목사항_A사_신고건1_20261128"
    assert (
        google_sheet.sheet_title(
            "A", 3, date(2026, 12, 4), vessel="26TESTCARGO", factory="CN900000009"
        )
        == "품목사항_A사_신고건3_26TESTCARGO_CN900000009_20261204"
    )
    assert (
        google_sheet.sheet_title("A", 3, date(2026, 12, 4), vessel="모선명:GOOD SHIP", factory="")
        == "품목사항_A사_신고건3_GOOD_SHIP_20261204"
    )


def test_creates_sheet_in_folder_with_rows(client, fake_google):  # noqa: F811
    decls = _upload_a(client)
    ok = client.post("/api/judge/item-sheet/bulk", json={"shipper_id": "A"}).json()["included"]
    did = ok[0]["declaration_id"]
    r = client.post(
        "/api/judge/item-sheet/google", params={"shipper_id": "A", "declaration_id": did}
    )
    out = r.json()
    assert r.status_code == 200 and out["ok"], out
    assert out["title"].startswith("품목사항_A사_신고건")
    n_rows = len(next(d for d in decls if d["declaration_id"] == did)["row_ids"])
    assert out["rows"] == n_rows
    # 12/08: 화주 폴더(A사, 없으면 만듦) → 결과물 폴더를 찾고 없으면 만든 뒤 그 안에 시트
    posts = [(u, k) for m, u, k in fake_google if m == "POST" and "drive" in u]
    folder_made, result_made, sheet_made = (p[1]["json"] for p in posts[:3])
    assert folder_made["name"] == "A사" and folder_made["parents"] == ["FOLDER-TEST"]
    assert folder_made["mimeType"] == google_sheet.FOLDER_MIME
    assert result_made["name"] == google_sheet.RESULT_DIR and result_made["parents"] == ["SHEET1"]
    assert sheet_made["mimeType"] == google_sheet.SHEET_MIME and sheet_made["parents"] == ["SHEET1"]
    m2, u2, k2 = next(
        c for c in reversed(fake_google) if c[0] == "PUT"
    )  # 값 쓰기(뒤에 모양 요청이 붙음, 12/04)
    assert m2 == "PUT" and "SHEET1" in u2 and k2["params"]["valueInputOption"] == "RAW"
    assert len(k2["json"]["values"]) == n_rows + 1  # 머리글 + 그 신고건 행


def test_no_folder_or_login_makes_nothing(client, monkeypatch):  # noqa: F811
    decls = _upload_a(client)
    did = decls[0]["declaration_id"]
    monkeypatch.setattr(google_sheet, "folder_id", lambda: "")
    out = client.post(
        "/api/judge/item-sheet/google", params={"shipper_id": "A", "declaration_id": did}
    ).json()
    assert out["ok"] is False


def test_folder_is_write_drive(monkeypatch):
    """맨 위 폴더 = DRIVE_WRITE_FOLDER_ID(12/08 통합: ITEM_SHEET_FOLDER_ID 없앰). 없으면 빈 값(안 만듦)."""
    from app.core.config import get_settings

    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "WRITE-ROOT")
    get_settings.cache_clear()
    try:
        assert google_sheet.folder_id() == "WRITE-ROOT"
        monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "")
        get_settings.cache_clear()
        assert google_sheet.folder_id() == ""
    finally:
        get_settings.cache_clear()


def test_results_go_to_shipper_result_folder(monkeypatch):
    """결과물 폴더 = root/<화주>/결과물/ (12/08). 없으면 만들고, 있으면 그대로 쓴다."""
    made: list[tuple[str, str]] = []
    existing = {("ROOT", "A사"): "fA"}

    def fake_call(method, url, h, params=None, json=None):
        if method == "GET":
            q = params["q"]
            name = q.split("name = '")[1].split("'")[0]
            parent = q.split("and '")[1].split("'")[0]
            fid = existing.get((parent, name))
            return {"files": [{"id": fid}] if fid else []}
        made.append((json["parents"][0], json["name"]))
        return {"id": f"new-{json['name']}"}

    monkeypatch.setattr(google_sheet, "_call", fake_call)
    monkeypatch.setattr(google_sheet, "_shipper_folders", {})
    monkeypatch.setattr(drive_folders, "base_child", _read_only_drive)
    assert google_sheet.shipper_folder("ROOT", "A", {}) == "new-결과물"
    assert made == [("fA", "결과물")]


def test_only_picked_rows_go_to_sheet(client, fake_google):  # noqa: F811
    """검역이력에서 체크한 행만 시트에(12/04 [품목사항으로 ▶] 자동 시트). 다른 신고건 행이면 만들지 않음."""
    decls = _upload_a(client)
    ok = client.post("/api/judge/item-sheet/bulk", json={"shipper_id": "A"}).json()["included"]
    ok_ids = {d["declaration_id"] for d in ok}
    d = next(x for x in decls if x["declaration_id"] in ok_ids)
    one = d["row_ids"][0]
    out = client.post(
        "/api/judge/item-sheet/google",
        params={"shipper_id": "A", "declaration_id": d["declaration_id"], "row_ids": one},
    ).json()
    assert out["ok"] and out["rows"] == 1, out
    put = next(c for c in reversed(fake_google) if c[0] == "PUT")
    assert len(put[2]["json"]["values"]) == 2  # 머리글 + 고른 1행
    bad = client.post(
        "/api/judge/item-sheet/google",
        params={"shipper_id": "A", "declaration_id": d["declaration_id"], "row_ids": "nope"},
    ).json()
    assert not bad["ok"] and "고른 행" in bad["reason"]


def test_inbox_defaults_to_write_drive(monkeypatch):
    """12/08 통합: DRIVE_INBOX_FOLDER_ID가 비면 DRIVE_WRITE_FOLDER_ID 하나로 읽고 쓴다."""
    from app.core.config import get_settings

    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "")
    monkeypatch.setenv("DRIVE_WRITE_FOLDER_ID", "ONE-ROOT")
    get_settings.cache_clear()
    try:
        assert get_settings().drive_inbox_folder_id == "ONE-ROOT"
        monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "OTHER")
        get_settings.cache_clear()
        assert get_settings().drive_inbox_folder_id == "OTHER"
    finally:
        get_settings.cache_clear()


# ---- 12/09: 결과물 = 기업 설정에 연결된 화주 폴더 안 '결과물'(A4 drive_folders.base_child) ----
def test_result_folder_is_linked_folder_result(monkeypatch):
    """연결 폴더의 결과물 폴더 ID를 그대로 쓰고, 'A사' 이름 폴더를 따로 찾거나 만들지 않는다."""
    asked = []
    monkeypatch.setattr(google_sheet, "_shipper_folders", {})
    monkeypatch.setattr(
        drive_folders,
        "base_child",
        lambda sid, name, h: asked.append((sid, name)) or "linked-result",
    )
    monkeypatch.setattr(drive_folders, "folder_id_for", lambda sid: "link-1")

    def no_call(*a, **k):
        raise AssertionError("이름으로 찾거나 만들면 안 된다")

    monkeypatch.setattr(google_sheet, "_call", no_call)
    assert google_sheet.shipper_folder("ROOT", "S0003", {}) == "linked-result"
    assert asked == [("S0003", google_sheet.RESULT_DIR)]
    # 같은 연결이면 다시 묻지 않음(캐시), 연결이 바뀌면 다시 찾는다
    assert google_sheet.shipper_folder("ROOT", "S0003", {}) == "linked-result" and len(asked) == 1
    monkeypatch.setattr(drive_folders, "folder_id_for", lambda sid: "link-2")
    google_sheet.shipper_folder("ROOT", "S0003", {})
    assert len(asked) == 2


@pytest.mark.parametrize(
    "code",
    [
        "shipper_folder_missing",
        "shipper_folder_ambiguous",
        "drive_permission_denied",
        "google_error",
    ],
)
def test_result_folder_errors_stop_without_other_location(monkeypatch, code):
    """화주 폴더 없음·겹침·권한·통신 오류면 멈춘다(예전 'A사' 위치 등 다른 곳에 만들지 않음)."""
    monkeypatch.setattr(google_sheet, "_shipper_folders", {})

    def fail(*a, **k):
        raise AppError(code, "x", 409)

    def no_call(*a, **k):
        raise AssertionError("다른 위치에 만들면 안 된다")

    monkeypatch.setattr(drive_folders, "base_child", fail)
    monkeypatch.setattr(google_sheet, "_call", no_call)
    with pytest.raises(AppError) as e:
        google_sheet.shipper_folder("ROOT", "A", {})
    assert e.value.code == code
