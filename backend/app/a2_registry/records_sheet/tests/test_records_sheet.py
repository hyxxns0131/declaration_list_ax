import io

import pytest
from openpyxl import load_workbook

from app.a2_registry.records_sheet import service as rs
from app.core.errors import AppError
from app.core.schema.record import Record, RecordUse, SamplePart


def _recs() -> list[Record]:
    return [
        Record(
            record_no="202600000001",
            factory_code="F001",
            factory_name="가상공장",
            materials=["폴리프로필렌", "금속제"],
            products=["M-1", "M-2"],
            approved_on="2026-01-02",
            expires_on="2031-01-02",
            uses=[RecordUse(model="M-1", kind="정밀")],
        ),
        Record(
            record_no="202000000002",
            status="만료",
            approved_on="2020-01-01",
            expires_on="2025-01-01",
        ),
    ]


def test_row_values_follow_headers():
    v = rs.row_values(_recs()[0])
    assert len(v) == len(rs.HEADERS)
    row = dict(zip(rs.HEADERS, v, strict=True))
    assert row["실적접수번호"] == "202600000001"
    assert row["제품명"] == "M-1, M-2"
    assert row["만료일"] == "2031-01-02"
    assert dict(zip(rs.HEADERS, rs.row_values(_recs()[1]), strict=True))["제품명"] == rs.NO_NAME


def test_lines_group_factory_then_material_newest_first(monkeypatch):
    monkeypatch.setattr(rs, "alias_values", lambda v: v)
    recs = [
        Record(
            record_no="1",
            factory_name="F",
            factory_code="C1",
            materials=["도자기제"],
            approved_on="2024-01-01",
        ),
        Record(
            record_no="2",
            factory_name="F",
            factory_code="C1",
            materials=["도자기제"],
            approved_on="2026-01-01",
        ),
        Record(
            record_no="3",
            factory_name="F",
            factory_code="C1",
            materials=["스테인레스"],
            approved_on="2025-01-01",
        ),
        Record(
            record_no="4",
            factory_name="G",
            factory_code="C2",
            materials=["도자기제"],
            spec_class="깊이 2.5cm 미만",
        ),
    ]
    ls = rs.lines(recs)
    kinds = [x["kind"] for x in ls]
    assert kinds == [
        "factory",
        "material",
        "header",
        "row",
        "row",
        "blank",
        "material",
        "header",
        "row",
        "blank",
        "factory",
        "material",
        "header",
        "row",
    ]
    assert ls[0]["text"] == "F (C1)"
    assert [x["record_no"] for x in ls if x["kind"] == "row"] == ["2", "1", "3", "4"]
    assert ls[11]["spec"] == "규격 구분: 깊이 2.5cm 미만"
    flat = rs.plain_rows(ls)
    assert all(len(r) == len(rs.HEADERS) for r in flat)
    assert flat[2] == rs.HEADERS


def test_to_change_lists_dates_and_readonly():
    assert rs.to_change("제품명", "A\nB, A") == {"products": ["A", "B"]}
    assert rs.to_change("제품명", rs.NO_NAME) == {"products": []}
    assert rs.to_change("승인일", "2024.05.06") == {"approved_on": "2024-05-06"}
    assert rs.to_change("승인일", "") == {"approved_on": None}
    assert rs.to_change("비고", " 메모 ") == {"memo": "메모"}
    with pytest.raises(AppError):
        rs.to_change("실적접수번호", "1")  # 실적의 열쇠
    with pytest.raises(AppError):
        rs.to_change("승인일", "언젠가")


def test_export_xlsx_grouped(monkeypatch):
    monkeypatch.setattr(rs, "_records", lambda sid: _recs())
    name, data = rs.export_xlsx("A")
    assert name.startswith("실적관리_A사_") and name.endswith(".xlsx")
    ws = load_workbook(io.BytesIO(data)).active
    vals = [[c.value for c in row] for row in ws.iter_rows()]
    assert rs.HEADERS in vals
    nos = [r[rs.HEADERS.index("실적접수번호")] for r in vals]
    assert "202600000001" in nos and "202000000002" in nos


def test_sync_without_folder_or_login(monkeypatch):
    monkeypatch.setattr(rs, "folder_id", lambda: "")
    assert rs.sync("A")["ok"] is False
    monkeypatch.setattr(rs, "folder_id", lambda: "root")
    monkeypatch.setattr(rs.google_auth, "headers", lambda: None)
    assert rs.sync("A")["ok"] is False


def test_sync_writes_once_then_skips(monkeypatch, tmp_path):
    calls: list[tuple[str, str]] = []

    def fake_call(method, url, h, **kw):
        calls.append((method, url))
        if method == "POST" and url == rs.DRIVE_FILES:
            return {"id": "S1", "webViewLink": "u"}
        if method == "GET" and url == rs.DRIVE_FILES:
            return {"files": []}
        if method == "GET" and url == f"{rs.DRIVE_FILES}/S1":
            return {"id": "S1", "webViewLink": "u"}
        return {}

    monkeypatch.setattr(rs, "folder_id", lambda: "root")
    monkeypatch.setattr(rs.google_auth, "headers", lambda: {"Authorization": "x"})
    monkeypatch.setattr(rs, "shipper_folder", lambda root, sid, h: "fA")
    monkeypatch.setattr(rs, "_records", lambda sid: _recs())
    monkeypatch.setattr(rs, "_cache_path", lambda: tmp_path / "record_sheets.json")
    monkeypatch.setattr(rs, "_call", fake_call)
    first = rs.sync("A")
    assert first["ok"] and not first.get("unchanged") and first["rows"] == 2
    assert any(m == "PUT" for m, _ in calls)
    calls.clear()
    second = rs.sync("A")
    assert second["unchanged"] is True
    assert not any(m == "PUT" for m, _ in calls)


def test_expiry_edit_moves_approval(monkeypatch):
    monkeypatch.setattr(rs.get_settings(), "record_valid_years", 5, raising=False)
    assert rs.to_change("만료일", "2031-03-04") == {"approved_on": "2026-03-04"}
    assert rs.to_change("만료일", "") == {"approved_on": None}


def test_sample_part_edits():
    rec = Record(
        record_no="1",
        sample_parts=[
            SamplePart(material="도자기제", color="노랑"),
            SamplePart(material="도자기제", color="파랑"),
        ],
    )
    one = rs.to_change("검체 재질", "유리제", rec)["sample_parts"]
    assert [p.material for p in one] == ["유리제", "유리제"]
    assert [p.color for p in one] == ["노랑", "파랑"]  # 다른 칸은 그대로
    many = rs.to_change("색상", "흰색, 검정, 빨강", rec)["sample_parts"]
    assert [p.color for p in many] == ["흰색", "검정", "빨강"]
    assert rs.to_change("부품", "뚜껑", Record(record_no="2"))["sample_parts"][0].part == "뚜껑"


def test_need_marks_empty_check_columns(monkeypatch):
    monkeypatch.setattr(rs, "alias_values", lambda v: v)
    ls = rs.lines([Record(record_no="1", applied_on="2024-01-01")])
    row = next(x for x in ls if x["kind"] == "row")
    need = {rs.HEADERS[i] for i in row["need"]}
    assert need == {"검체 재질", "부품", "색상"}
    vals = rs.sheet_values(ls, "now")
    assert rs.NEED_TEXT in vals[-1]


def test_unit_tag_hidden_and_kept_on_edit():
    tag = "[단위 µg/cm2 | 납 8 | 카드뮴 0.7]"
    rec = Record(
        record_no="1", sample_parts=[SamplePart(material="유리제", part=f"바스켓 전면 {tag}")]
    )
    assert dict(zip(rs.HEADERS, rs.row_values(rec), strict=True))["부품"] == "바스켓 전면"
    got = rs.to_change("부품", "뚜껑", rec)["sample_parts"][0].part
    assert got == f"뚜껑 {tag}"
