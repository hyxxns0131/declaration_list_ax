"""엑셀 숫자는 표시 형식대로(인보이스에 보이는 값, 12/12 SAMC)."""

from openpyxl import Workbook

from app.a0_reader.extract.excel import format_decimals, read_excel, shown


def test_format_decimals():
    assert format_decimals("#,##0") == 0
    assert format_decimals("#,##0.00") == 2
    assert format_decimals('"USD"#,##0.00_);[Red](#,##0.00)') == 2
    assert format_decimals("General") is None
    assert format_decimals("yyyy-mm-dd") is None
    assert format_decimals("0%") is None


def test_shown():
    assert shown(4668.493846, "#,##0") == 4668
    assert shown(235484.99999999997, "#,##0.00") == 235485.0
    assert shown(1.5, "General") == 1.5
    assert shown("abc", "#,##0") == "abc"


def test_read_excel_uses_format(tmp_path):
    wb = Workbook()
    ws = wb.active
    ws["A1"], ws["B1"] = "amount", "amount2"
    ws["A2"], ws["B2"] = 4668.493846, 4668.493846
    ws["A2"].number_format = "#,##0"
    ws["B2"].number_format = "#,##0.00"
    p = tmp_path / "ci.xlsx"
    wb.save(p)
    grid = read_excel(p)
    assert grid[1][0] == 4668 and grid[1][1] == 4668.49
