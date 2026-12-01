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


def test_material_colors_same_text_same_color():
    """12/01: 재질 글자가 완전히 같으면 같은 색, 다르면 다른 색(처음 나온 순서, 10색 반복), 빈 행은 색 없음."""
    from app.a3_judge.history_sheet.service import MATERIAL_COLORS, material_colors

    vals = [["안내"], ["재질"], ["가, 나"], ["가, 나"], [], ["가, 나, 다"], ["가, 나"]]
    got = dict(material_colors(vals, 0))
    assert got[2] == got[3] == got[6] == MATERIAL_COLORS[0]
    assert got[5] == MATERIAL_COLORS[1]
    assert 4 not in got
