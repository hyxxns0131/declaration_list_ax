from app.a2_registry.records_sheet import fill
from app.core.schema.history import C_MATERIAL, C_RECORD, COLOR_COLUMN, HistoryRow
from app.core.schema.record import Record, SamplePart


def _row(record: str, material: str, color: str = "") -> HistoryRow:
    r = HistoryRow(row_id=record + material, shipper_id="B")
    r.set_ai(C_RECORD, record)
    r.set_ai(C_MATERIAL, material)
    if color:
        r.set_ai(COLOR_COLUMN, color)
    return r


def test_rows_by_record_and_parts():
    rows = [
        _row("202300000001 (2023.01.02)", "고무제, 폴리프로필렌", "흰색"),
        _row("202300000001 (2023.01.02)", "폴리프로필렌", "검정"),
        _row("202400000009 (2024.01.02)", "유리제"),
    ]
    by = fill.rows_by_record(rows)
    assert len(by["202300000001"]) == 2
    parts = fill.parts_from_history(by["202300000001"])
    assert [p.material for p in parts] == ["고무제", "폴리프로필렌"]
    assert all(p.color == "흰색, 검정" for p in parts)


def test_fill_record_keeps_existing_and_uses_unipass(monkeypatch):
    monkeypatch.setattr(
        fill, "_approval", lambda no, pre: {"applied": "2023-01-01", "ntfc": "2BB2023100000001"}
    )
    rec = Record(record_no="202300000001")
    done = fill.fill_record(rec, [_row("202300000001", "도자기제")], ["2BB"])
    assert done == ["신청일", "검체 재질"]
    assert rec.applied_on == "2023-01-01" and rec.sample_parts[0].material == "도자기제"
    assert {e.source for e in rec.evidence} == {"UNIPASS", "HISTORY"}
    kept = Record(
        record_no="202300000002",
        applied_on="2020-01-01",
        sample_parts=[SamplePart(material="유리제")],
    )
    assert fill.fill_record(kept, [_row("202300000002", "도자기제")], ["2BB"]) == []
    assert kept.sample_parts[0].material == "유리제"


def test_fill_record_without_unipass():
    rec = Record(record_no="202300000003")
    assert fill.fill_record(rec, [], None) == []
    assert rec.applied_on is None
