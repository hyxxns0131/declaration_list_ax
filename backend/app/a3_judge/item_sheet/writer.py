"""품목사항 엑셀 쓰기: templates/item_sheet.xlsx(머리글만 다시 만든 양식, 기업 양식과 머리글·시트 이름 같음)에 값만 채운다. 담당: LSY [재사용] A3-5

양식 파일이 없으면 같은 머리글로 새로 만든다. 숫자 칸도 글자로 넣는다(앞자리 0 보존).
"""

from io import BytesIO
from pathlib import Path

from openpyxl import Workbook, load_workbook

from app.a3_judge.item_sheet.build import FORM_HEADERS, FORM_SHEET, ItemSheet
from app.a3_judge.item_sheet.fit import fit_xlsx
from app.core.config import REPO_ROOT

TEMPLATE = REPO_ROOT / "backend" / "templates" / "item_sheet.xlsx"


def new_template() -> Workbook:
    wb = Workbook()
    ws = wb.active
    ws.title = FORM_SHEET
    ws.append(list(FORM_HEADERS))
    return wb


def write_xlsx(sheet: ItemSheet, template: Path = TEMPLATE) -> bytes:
    wb = load_workbook(template) if template.exists() else new_template()
    ws = wb.active
    for values in sheet.rows:
        ws.append(values)
    fit_xlsx(ws, header_row=0)  # 위아래 가운데·칸 너비 = 내용(12/04 LSY)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
