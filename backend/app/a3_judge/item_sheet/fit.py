"""엑셀·구글 시트 모양 맞추기(12/04 LSY 요청): 위아래 가운데 정렬, 칸 너비 = 내용 길이(비고는 고정 너비, 넘치면 잘라 보임).
엑셀(openpyxl)과 구글 시트가 같은 너비 계산을 쓴다. 담당: LSY [신규]

너비는 글자 수로 어림한다(한글·한자 = 2칸, 나머지 = 1칸). 안내 문구처럼 긴 줄(skip_rows)은 너비 계산에서 뺀다.
"""

from collections.abc import Sequence

NOTE_HEADER = "비고"
MIN_CHARS = 6
MAX_CHARS = 60
NOTE_CHARS = 40  # 비고: 고정 너비(줄바꿈 없이 한 줄, 마우스·셀 클릭으로 전체 보기)
# 머리글 행: 화면 연한 하늘(frontend tokens colors.primarySoft) + 진한 남색 굵은 글자(colors.text), 12/07 LSY.
HEADER_FILL = "E7F2FD"  # 품목사항: 하늘색
# 검역이력 머리글: 회색(엑셀 기본 머리글처럼, 12/08 LSY 기업 피드백 — 품목사항 하늘색과 구분)
HISTORY_FILL = "D9D9D9"
HEADER_TEXT = "1E2A44"
PX_PER_CHAR = 8  # 구글 시트 픽셀 어림(기본 글꼴 10pt)


def _units(text: object) -> int:
    s = "" if text is None else str(text)
    return sum(2 if ord(ch) > 0x2E7F else 1 for ch in s)


def col_widths(
    values: Sequence[Sequence[object]], skip_rows: int = 0, header_row: int | None = None
) -> list[int]:
    """열마다 글자 칸 수(순수 함수). header_row의 머리글이 '비고'인 열은 NOTE_CHARS로 고정."""
    rows = list(values)[skip_rows:]
    width = max((len(r) for r in rows), default=0)
    out = []
    for c in range(width):
        w = max(
            (_units(r[c]) for r in rows if c < len(r) and not isinstance(r[c], bool)), default=0
        )
        out.append(min(MAX_CHARS, max(MIN_CHARS, w + 2)))
    if header_row is not None and header_row < len(values):
        for c, h in enumerate(values[header_row]):
            if h == NOTE_HEADER and c < len(out):
                out[c] = NOTE_CHARS
    return out


def fit_xlsx(
    ws, skip_rows: int = 0, header_row: int | None = None, fill_hex: str = HEADER_FILL
) -> None:
    """openpyxl 시트: 모든 칸 위아래 가운데 + 열 너비. 비고 열은 줄바꿈하지 않는다."""
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    values = [list(r) for r in ws.iter_rows(values_only=True)]
    for c, w in enumerate(col_widths(values, skip_rows, header_row), start=1):
        ws.column_dimensions[get_column_letter(c)].width = w
    middle = Alignment(vertical="center", wrap_text=False)
    for row in ws.iter_rows():
        for cell in row:
            cell.alignment = middle
    if header_row is not None:
        fill = PatternFill("solid", fgColor=fill_hex)
        for cell in ws[header_row + 1]:
            if cell.value is not None:
                cell.font = Font(bold=True, color=HEADER_TEXT)
                cell.fill = fill


def sheet_requests(
    gid: int,
    values: Sequence[Sequence[object]],
    skip_rows: int = 0,
    header_row: int | None = None,
    fill_hex: str = HEADER_FILL,
) -> list[dict]:
    """구글 시트 batchUpdate 요청(순수 함수): 전체 위아래 가운데·줄바꿈 없음(잘라 보임) + 열 너비(픽셀)."""
    reqs: list[dict] = [
        {
            "repeatCell": {
                "range": {"sheetId": gid},
                "cell": {
                    "userEnteredFormat": {"verticalAlignment": "MIDDLE", "wrapStrategy": "CLIP"}
                },
                "fields": "userEnteredFormat.verticalAlignment,userEnteredFormat.wrapStrategy",
            }
        }
    ]
    if header_row is not None and header_row < len(values):

        def _rgb(h: str) -> dict:
            return {
                k: int(h[i : i + 2], 16) / 255 for k, i in (("red", 0), ("green", 2), ("blue", 4))
            }

        rgb = _rgb(fill_hex)
        reqs.append(
            {
                "repeatCell": {
                    "range": {
                        "sheetId": gid,
                        "startRowIndex": header_row,
                        "endRowIndex": header_row + 1,
                        "startColumnIndex": 0,
                        "endColumnIndex": len(values[header_row]),
                    },
                    "cell": {
                        "userEnteredFormat": {
                            "backgroundColor": rgb,
                            "textFormat": {"bold": True, "foregroundColor": _rgb(HEADER_TEXT)},
                        }
                    },
                    "fields": "userEnteredFormat.backgroundColor,userEnteredFormat.textFormat.bold,"
                    "userEnteredFormat.textFormat.foregroundColor",
                }
            }
        )
    for c, w in enumerate(col_widths(values, skip_rows, header_row)):
        reqs.append(
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": gid,
                        "dimension": "COLUMNS",
                        "startIndex": c,
                        "endIndex": c + 1,
                    },
                    "properties": {"pixelSize": w * PX_PER_CHAR},
                    "fields": "pixelSize",
                }
            }
        )
    return reqs
