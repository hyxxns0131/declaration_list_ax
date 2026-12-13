"""실적번호별 품목 — 가상 A사(모델명)·B사(모델명 없음) 행."""

from app.a3_judge.item_sheet.record_map import record_map
from app.core.schema.history import C_RECORD, HistoryRow


def _row(rid: str, model: str, record: str) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="T", model=model)
    r.set_ai(C_RECORD, record)
    return r


def test_one_record_shows_nothing():
    rows = [_row("a", "M1", "202300000001 (2023.01.01)"), _row("b", "M2", "202300000001")]
    assert record_map(rows) == []


def test_models_when_all_have_model():
    rows = [
        _row("a", "M1", "202300000001 (2023.01.01)"),
        _row("b", "M2", "202300000002 (2023.02.01)"),
        _row("c", "M3", "202300000001"),
    ]
    assert record_map(rows) == [
        {"record_no": "202300000001", "items": ["M1", "M3"]},
        {"record_no": "202300000002", "items": ["M2"]},
    ]


def test_row_numbers_when_model_missing():
    rows = [
        _row("a", "", "202300000001"),
        _row("b", "", "202300000002"),
        _row("c", "", "202300000002"),
    ]
    assert record_map(rows) == [
        {"record_no": "202300000001", "items": ["1번"]},
        {"record_no": "202300000002", "items": ["2번", "3번"]},
    ]


def test_part_record_in_one_cell():
    rows = [_row("a", "M1", "202300000001 (2023.01.01) / 뚜껑: 202300000003 (2023.03.01)")]
    assert [m["record_no"] for m in record_map(rows)] == ["202300000001", "202300000003"]
