import io

import pytest
from openpyxl import load_workbook

from app.a2_registry.records_sheet import service as rs
from app.core.errors import AppError
from app.core.schema.record import Record, RecordUse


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
    assert row["재질"] == "폴리프로필렌, 금속제"
    assert row["실적 인정 모델"] == "M-1, M-2"
    assert row["서류검사 내역"] == "M-1(정밀)"
    assert row["만료일"] == "2031-01-02"


def test_to_change_lists_dates_and_readonly():
    assert rs.to_change("재질", "폴리프로필렌, 금속제") == {"materials": ["금속제", "폴리프로필렌"]}
    assert rs.to_change("실적 인정 모델", "A\nB") == {"products": ["A", "B"]}
    assert rs.to_change("승인일", "2024.05.06") == {"approved_on": "2024-05-06"}
    assert rs.to_change("승인일", "") == {"approved_on": None}
    with pytest.raises(AppError):
        rs.to_change("만료일", "2030-01-01")  # 계산 값
    with pytest.raises(AppError):
        rs.to_change("승인일", "언젠가")


def test_export_xlsx_has_header_and_rows(monkeypatch):
    monkeypatch.setattr(rs, "_records", lambda sid: _recs())
    name, data = rs.export_xlsx("A")
    assert name.startswith("실적관리_A사_") and name.endswith(".xlsx")
    ws = load_workbook(io.BytesIO(data)).active
    assert [c.value for c in ws[1]] == rs.HEADERS
    assert ws.cell(2, 1).value == "202600000001"
    assert ws.cell(3, 2).value == "만료"
    assert ws.cell(3, 1).font.strike  # 만료 행은 취소선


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
