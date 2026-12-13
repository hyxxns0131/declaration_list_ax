"""엑셀(xlsx·xls) → 칸 격자(행 목록). 담당: KHS [개선] A0-1 (기존 document_loader.py)"""

import re
from pathlib import Path

Grid = list[list[object]]


def _trim(rows: Grid) -> Grid:
    out = []
    for r in rows:
        r = list(r)
        while r and (r[-1] is None or str(r[-1]).strip() == ""):
            r.pop()
        out.append(r)
    return out


_QUOTED = re.compile(r'"[^"]*"|\[[^\]]*\]|\\.')


def format_decimals(fmt: str | None) -> int | None:
    """엑셀 표시 형식의 소수 자리수. '#,##0' → 0, '#,##0.00' → 2. 'General'·날짜·글자·백분율 → None(그대로)."""
    if not fmt or fmt.strip().lower() == "general":
        return None
    sec = _QUOTED.sub("", fmt.split(";")[0])
    if "%" in sec or "@" in sec or re.search(r"[ymdhs]", sec, re.I) or not re.search(r"[0#?]", sec):
        return None
    m = re.search(r"\.([0#?]+)", sec)
    return len(m.group(1)) if m else 0


def shown(value: object, fmt: str | None) -> object:
    """엑셀 칸 값을 화면에 보이는 값으로(12/12 SAMC: 금액은 무조건 인보이스에 보이는 값 기준).
    수식 저장값 4668.493846이 '#,##0'으로 보이면 4668. 숫자가 아니거나 형식을 모르면 그대로."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return value
    d = format_decimals(fmt)
    if d is None:
        return value
    v = round(float(value), d)
    return int(v) if d == 0 else v


def _xlsx_rows(ws) -> Grid:  # type: ignore[no-untyped-def]
    return [
        [shown(c.value, getattr(c, "number_format", None)) for c in r] for r in ws.iter_rows()
    ]


def _xls_rows(book, sheet) -> Grid:  # type: ignore[no-untyped-def]
    rows: Grid = []
    for i in range(sheet.nrows):
        row: list[object] = []
        for j in range(sheet.ncols):
            v = sheet.cell_value(i, j)
            fmt = None
            try:
                xf = book.xf_list[sheet.cell_xf_index(i, j)]
                fmt = book.format_map[xf.format_key].format_str
            except Exception:  # 서식 정보가 없는 파일
                fmt = None
            row.append(shown(v, fmt))
        rows.append(row)
    return rows


def _open_xls(path: Path):  # type: ignore[no-untyped-def]
    import xlrd

    try:
        return xlrd.open_workbook(str(path), formatting_info=True)
    except Exception:  # 서식을 못 읽는 파일은 값만
        return xlrd.open_workbook(str(path))


def read_excel(path: Path) -> Grid:
    """첫 번째로 내용이 있는 시트의 모든 행. 수식은 계산된 값, 숫자는 표시 형식대로(보이는 값)."""
    if path.suffix.lower() == ".xls":
        book = _open_xls(path)
        for sheet in book.sheets():
            rows = _xls_rows(book, sheet)
            if any(any(str(c).strip() for c in r) for r in rows):
                return _trim(rows)
        return []

    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        for ws in wb.worksheets:
            rows = _xlsx_rows(ws)
            if any(any(c is not None and str(c).strip() for c in r) for r in rows):
                return _trim(rows)
        return []
    finally:
        wb.close()


def read_excel_sheets(path: Path) -> list[tuple[str, Grid]]:
    """내용이 있는 시트 전부 [(시트 이름, 격자)]. 한 파일에 CI·PL·부분품 시트가 같이 있는 경우(HS 11/26 실제 샘플)."""
    out: list[tuple[str, Grid]] = []
    if path.suffix.lower() == ".xls":
        book = _open_xls(path)
        for sheet in book.sheets():
            rows = _xls_rows(book, sheet)
            if any(any(str(c).strip() for c in r) for r in rows):
                out.append((sheet.name, _trim(rows)))
        return out

    from openpyxl import load_workbook

    wb = load_workbook(path, data_only=True, read_only=True)
    try:
        for ws in wb.worksheets:
            rows = _xlsx_rows(ws)
            if any(any(c is not None and str(c).strip() for c in r) for r in rows):
                out.append((ws.title, _trim(rows)))
        return out
    finally:
        wb.close()
