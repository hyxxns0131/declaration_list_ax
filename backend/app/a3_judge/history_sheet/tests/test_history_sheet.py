from app.a3_judge.history_sheet.service import NOTICE, build_values
from app.core.schema.history import COLUMNS, HistoryRow


def _row(rid: str, bl: str) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A")
    r.set_ai("B/L Number", bl)
    return r


def test_build_values_blank_row_between_declarations_and_final_first():
    a, b, c = _row("a", "BL1"), _row("b", "BL2"), _row("c", "BL3")
    b.cells["B/L Number"].final_value = "BL2-고침"
    vals = build_values("A", [a, b, c], [["a"], ["b"]], "2026-12-01 10:00")
    assert vals[0][0].startswith(NOTICE)
    assert vals[1] == list(COLUMNS)
    assert vals[2][0] == "BL1"
    assert vals[3] == []  # 신고건 경계
    assert vals[4][0] == "BL2-고침"  # 확정 값 우선
    assert vals[5] == [] and vals[6][0] == "BL3"  # 신고건 밖 행은 맨 뒤
