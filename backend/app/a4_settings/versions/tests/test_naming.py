"""버전 이름 = 검역이력 엑셀 파일 이름(회의 결정 12/05). 가상 데이터만, 실제 Supabase 쓰기 없음.

확인: 이름 형식 / Supabase 기록 이름은 core 번호만(PC 보관 기록·다른 PC·정정과 무관) /
PC 보관 기록은 고정 식별자(보관 key) / 목록 이름 = 내려받은 파일 이름 /
과거 엑셀은 보관된 결과물로만 + 결과물 범위 안내(확정 행만, 미확정 N행 제외 / 확인 불가) / 결과물 없으면 404.
"""

from io import BytesIO
from urllib.parse import unquote

from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app.a4_settings.engine.service import get_rules
from app.a4_settings.shippers.tests.new_shipper import create_configured
from app.a4_settings.versions import held, naming
from app.a4_settings.versions import service as versions
from app.a4_settings.versions.tests.test_version_view import (  # noqa: F401  (fixture 재사용)
    ROW,
    SNAP,
    TOKEN,
    rules,
    supa,
)
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.history import HistoryRow
from app.core.storage import rule_versions, work_db

SNAP_FINAL = {
    **SNAP,
    "counts": {"rows": 2, "declarations": 1, "unconfirmed": 3, "only_final": True},
}


def _cells(data: bytes) -> list[list[str]]:
    ws = load_workbook(BytesIO(data)).active
    return [["" if v is None else str(v) for v in row] for row in ws.iter_rows(values_only=True)]


def _hold(snapshot: dict, valid_to: str = "2026-12-05", sid: str = "A") -> dict:
    """예전(12/05 전)에 PC에 보관된 시작일 미상 기록 흉내 — 지금 코드는 기본 화주를 보관하지 않는다."""
    return held.add(
        sid,
        pseudonym="A사",
        reasons=[held.START_UNKNOWN],
        started_at=None,
        valid_to=valid_to,
        changed=[{"key": "color_check", "before": False, "after": True}],
        rules={"color_check": False},
        snapshot=snapshot,
    )


def _supa_row(**kw) -> dict:
    return {**ROW, "version_no": 1, "valid_from": "2026-12-05", "valid_to": "2026-12-05", **kw}


def test_label_format_examples():
    assert naming.version_label("A사", 1, None, "2026-12-05") == "A사_규칙_v1_시작일미상-20261205"
    assert (
        naming.filename("A사_규칙_v1_시작일미상-20261205") == "A사_규칙_v1_시작일미상-20261205.xlsx"
    )
    a = naming.version_label("A사", 2, "2026-12-05T09:00:00+09:00", "2026-12-05")
    b = naming.version_label("A사", 3, "2026-12-05T11:00:00+09:00", "2026-12-05")
    assert (
        a == "A사_규칙_v2_20261205-20261205" and b == "A사_규칙_v3_20261205-20261205"
    )  # 같은 날도 번호로 구분
    assert naming.version_label("A사", 4, "2026-12-05", None) == "A사_규칙_v4_20261205-미정"
    assert (
        naming.version_label("B사", None, "2026-12-05T10:00:00+09:00", None)
        == "B사_규칙_현재_20261205-진행중"
    )
    assert (
        naming.version_label("C 사/", 1, None, None) == "C사_규칙_v1_시작일미상-미정"
    )  # 파일에 못 쓰는 글자 제거
    assert (
        naming.held_label("C사", "ab12cd34ef56", None, "2026-12-05")
        == "C사_규칙_보관-ab12cd34ef56_시작일미상-20261205"
    )


def test_snapshot_note_final_only_and_unknown_count():
    assert naming.snapshot_note(SNAP_FINAL, past=True) == "확인함·승인 행만 기록 / 미확정 3행 제외"
    zero = {"counts": {"unconfirmed": 0, "only_final": True}}
    assert (
        naming.snapshot_note(zero, past=True) == "확인함·승인 행만 기록 / 미확정 0행 제외"
    )  # 기록된 0은 0
    # 제외 개수가 없는 옛 기록은 0으로 추정하지 않는다
    assert (
        naming.snapshot_note(SNAP, past=True)
        == "확인함·승인 행만 기록 / 미확정 제외 행 수 확인 불가"
    )
    assert naming.snapshot_note(None, past=True).endswith("확인 불가")
    assert (
        naming.snapshot_note(SNAP_FINAL, past=False) == "지금 검역이력 행 전체(확정 안 된 행 포함)"
    )


def test_history_xlsx_note_header_and_saved_rows():
    out = _cells(naming.history_xlsx(SNAP_FINAL, naming.snapshot_note(SNAP_FINAL, past=True)))
    assert out[0][0] == "확인함·승인 행만 기록 / 미확정 3행 제외"
    assert out[1] == SNAP["history"]["columns"]
    assert (
        out[2][0] == "BLV1" and all(v == "" for v in out[3]) and out[4][0] == "BLV2"
    )  # 빈 줄 = 신고건 경계
    assert naming.history_xlsx({}) is None and naming.history_xlsx(None) is None


def test_supabase_label_uses_core_number_only(rules, supa, monkeypatch, tmp_path):  # noqa: F811
    supa["rows"] = [_supa_row()]
    alone = versions.list_view("A", TOKEN)["versions"][0]["label"]
    assert alone == "A사_규칙_v1_20261205-20261205"
    _hold(SNAP)  # 이 PC에 보관 기록이 생겨도
    _hold(SNAP, valid_to="2026-12-06")
    assert versions.list_view("A", TOKEN)["versions"][0]["label"] == alone
    assert versions.version_view("A", 11, TOKEN)["version"]["label"] == alone
    # 다른 PC 흉내: 보관 기록이 없는 새 DATA_DIR
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "other_pc"))
    get_settings.cache_clear()
    assert held.for_shipper("A") == []
    assert versions.list_view("A", TOKEN)["versions"][0]["label"] == alone


def test_label_keeps_first_end_date_even_with_old_fix_lines():
    item = {
        "version_no": 2,
        "valid_from": "2026-12-01",
        "valid_to": "2026-12-09",
        "valid_to_original": "2026-12-05",
    }
    assert versions._version_named("A", item)["label"] == "A사_규칙_v2_20261201-20261205"


def test_held_label_is_fixed_by_key_and_separate_from_supabase(rules, supa):  # noqa: F811
    h1 = _hold(SNAP)
    first = versions.list_view("A", TOKEN)["held"][0]["label"]
    assert first == f"A사_규칙_보관-{h1['key']}_시작일미상-20261205"
    _hold(SNAP, valid_to="2026-12-07")  # 기록이 더 쌓여도
    labels = {x["key"]: x["label"] for x in versions.list_view("A", TOKEN)["held"]}
    assert labels[h1["key"]] == first
    assert versions.held_view("A", h1["key"])["version"]["label"] == first
    # Supabase 기록과 같은 기록이라고 확인할 식별자가 없으므로 합치지 않고 둘 다 보인다
    supa["rows"] = [_supa_row(valid_from=None, start_unknown=True)]
    out = versions.list_view("A", TOKEN)
    assert len(out["versions"]) == 1 and len(out["held"]) == 2
    assert out["versions"][0]["label"] not in labels.values()


def test_past_version_xlsx_uses_saved_snapshot_not_current_rows(rules, supa):  # noqa: F811
    r = HistoryRow(row_id="r1", shipper_id="A")
    r.set_ai("B/L Number", "BLNOW1")
    r.cells["B/L Number"].final_value = "BLNOW1-FIX"
    work_db.save_rows([r])
    h = _hold(SNAP)
    supa["rows"] = [_supa_row(snapshot=SNAP_FINAL)]
    labels = versions.list_view("A", TOKEN)

    name, data = versions.held_xlsx("A", h["key"])
    assert name == labels["held"][0]["filename"]
    cells = _cells(data)
    assert cells[0][0].endswith("확인 불가")  # 옛 기록: 제외 개수 없음
    assert cells[2][0] == "BLV1" and "BLNOW1-FIX" not in str(cells)

    one = versions.version_view("A", 11, TOKEN)["version"]
    assert one["snapshot_note"] == "확인함·승인 행만 기록 / 미확정 3행 제외"
    name, data = versions.version_xlsx("A", 11, TOKEN)
    assert name == labels["versions"][0]["filename"] == one["filename"]
    cells = _cells(data)
    assert cells[0][0] == one["snapshot_note"] and "BLNOW1-FIX" not in str(cells)
    assert work_db.get_row("r1").cells["B/L Number"].final_value == "BLNOW1-FIX"  # 지금 행 그대로


def test_current_xlsx_named_in_progress(rules, supa):  # noqa: F811
    r = HistoryRow(row_id="r1", shipper_id="A")
    r.set_ai("B/L Number", "BLNOW1")
    work_db.save_rows([r])
    since = "2026-12-05T10:00:00.123456+09:00"
    view = versions.current_view("A", get_rules("A", rules), since)
    name, data = versions.current_xlsx("A", get_rules("A", rules), since)
    assert view["label"] == "A사_규칙_현재_20261205-진행중" and name == view["filename"]
    cells = _cells(data)
    assert cells[0][0] == view["snapshot_note"] == naming.NOTE_CURRENT and "BLNOW1" in str(cells)


def test_no_snapshot_history_is_404(rules, supa):  # noqa: F811
    h = _hold({"snapshot_version": 1})
    try:
        versions.held_xlsx("A", h["key"])
    except AppError as e:
        assert e.status == 404 and e.code == versions.NO_HISTORY
    else:
        raise AssertionError("결과물이 없으면 엑셀을 만들지 않아야 함")


def test_api_download_filename_matches_screen_label(rules, supa, monkeypatch):  # noqa: F811
    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    h = _hold(SNAP)
    c = TestClient(app)
    base = "/api/settings/shippers/A/rule-versions"
    label = c.get(base).json()["held"][0]["filename"]
    res = c.get(f"{base}/held/{h['key']}/history.xlsx")
    assert res.status_code == 200
    assert unquote(res.headers["content-disposition"].split("filename*=UTF-8''", 1)[1]) == label
    assert _cells(res.content)[2][0] == "BLV1"
    cur = c.get(f"{base}/current/history.xlsx")
    assert (
        cur.status_code == 200 and "%ED%98%84%EC%9E%AC" in cur.headers["content-disposition"]
    )  # '현재'
    assert c.get(f"{base}/held/nope/history.xlsx").status_code == 404
    assert (
        c.get(f"{base}/11/history.xlsx").status_code == 404
    )  # 로그인 꺼짐 → Supabase 기록은 못 읽음


def test_record_change_start_unknown_goes_to_core_and_label_matches(rules, supa, monkeypatch):  # noqa: F811
    sent: list[dict] = []

    def fake_save(shipper_id, **kw):  # 실제 Supabase에 쓰지 않음
        sent.append(kw)
        return {"ok": True, "version_no": len(sent)}

    monkeypatch.setattr(rule_versions, "save_version", fake_save)
    before = get_rules("A", rules)
    after = before.model_copy(update={"color_check": not before.color_check})
    first = versions.record_change("A", before, after, None, TOKEN, "2026-12-05")
    assert first["status"] == versions.SAVED and held.for_shipper("A") == []  # PC 보관 안 함
    assert sent[0]["valid_from"] is None  # core가 start_unknown으로 올림(임의 날짜 없음)
    assert first["label"] == "A사_규칙_v1_시작일미상-20261205"
    since = "2026-12-05T10:00:00.000001+09:00"
    second = versions.record_change("A", after, before, since, TOKEN, "2026-12-05")
    assert second["label"] == "A사_규칙_v2_20261205-20261205" != first["label"]
    supa["rows"] = [_supa_row(version_no=2), _supa_row(id=10, valid_from=None, start_unknown=True)]
    assert [v["label"] for v in versions.list_view("A", TOKEN)["versions"]] == [
        second["label"],
        first["label"],
    ]


def test_new_shipper_still_held_with_fixed_label(rules, supa):  # noqa: F811

    sid = create_configured("TEST000000005", "C", rules)  # 12/08: 새 화주는 미설정 시작 → 모두 고른 뒤
    before = get_rules(sid, rules)
    after = before.model_copy(update={"color_check": not before.color_check})
    rec = versions.record_change(sid, before, after, None, TOKEN, "2026-12-05")
    assert rec["status"] == versions.HELD and supa["gets"] == []
    assert rec["label"] == f"C사_규칙_보관-{rec['held_key']}_시작일미상-20261205"
