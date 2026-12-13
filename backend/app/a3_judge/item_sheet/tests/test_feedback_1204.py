"""12/04 회의 피드백 검증: 같은 신고건에서 고른 행만, 기업 양식 머리글·열 순서, 여러 행 한 번에(가상 행)."""

from io import BytesIO

from openpyxl import load_workbook

from app.a3_judge.item_sheet.build import FORM_HEADERS, build_item_sheet
from app.a3_judge.item_sheet.tests.test_item_sheet import row, s
from app.a3_judge.item_sheet.validate import check_one_declaration
from app.a3_judge.item_sheet.writer import write_xlsx

FORM_ORDER = [
    "제품명(100)",
    "한글명(100)",
    "대표품목여부(Y or N)",
    "수량(10)",
    "순중량(10)",
    "과세가격(22)",
    "화물관리번호1(11)",
    "화물관리번호2(4)",
    "화물관리번호3(4)",
    "가공기간시작일(8)",
    "가공기간종료일(8)",
    "소비기한시작일(8)",
    "소비기한종료일(8)",
    "도축기간시작일(8)",
    "도축기간종료일(8)",
]


def test_picked_rows_only_in_order():
    """신고건 4행 중 2행만 골라도 그 2행만, 첫 행만 대표품목 Y."""
    picked = [row("m2"), row("m4")]
    assert check_one_declaration(picked, s()) == []
    sheet = build_item_sheet(picked)
    assert len(sheet.rows) == 2
    assert [r[2] for r in sheet.rows] == ["Y", "N"]
    assert "M2" in sheet.rows[0][0] and "M4" in sheet.rows[1][0]


def test_rows_from_two_declarations_rejected():
    other = row("x1", maker="다른공장 (CN900000002)")
    assert check_one_declaration([row("m1"), other], s())


def test_form_headers_and_columns_15():
    assert list(FORM_HEADERS) == FORM_ORDER
    sheet = build_item_sheet([row("m1"), row("m2"), row("m3")])
    assert all(len(r) == 15 for r in sheet.rows)
    ws = load_workbook(BytesIO(write_xlsx(sheet))).active
    assert [c.value for c in ws[1]] == FORM_ORDER
    assert ws.max_row == 4  # 머리글 + 3행(여러 행 한 번에)


def test_max_rows_per_declaration_default_5():
    rows = [row(f"m{i}") for i in range(6)]
    assert check_one_declaration(rows[:5], s(max_rows_per_declaration=5)) == []
    assert check_one_declaration(rows, s(max_rows_per_declaration=5))
