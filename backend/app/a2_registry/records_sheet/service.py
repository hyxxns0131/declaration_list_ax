"""실적 관리 표(엑셀처럼) · xlsx 내려받기 · 구글 시트 자동 반영. 담당: KHS [신규] A2-2 (HS 요청 12/07)

- 화면 '만료 알림 › 실적 관리'의 표와 같은 칸·같은 순서를 한 곳(COLUMNS)에서 정한다. 복사·xlsx·구글 시트가 모두 이 값을 쓴다.
- 고칠 수 있는 칸은 records.service.EDITABLE과 같은 칸만(실적접수번호·상태·만료일·서류검사 내역은 계산 값이라 읽기만).
- 구글 시트: 결과물 드라이브 화주 폴더(검역이력 시트와 같은 곳)에 '실적관리_{화주}사' 1개, 한 방향(프로그램 → 시트).
  값이 그대로면 다시 쓰지 않는다. 폴더 ID는 .env에만(공개 저장소). 화주명은 별칭(A사·B사)으로만.
- 구글 로그인·폴더가 없으면 아무것도 만들지 않고 이유만 돌려준다.
"""

import hashlib
import io
import json
from datetime import datetime

import httpx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

from app.a1_history.rows import service as rows_service
from app.a2_registry.records import service as records
from app.a3_judge.item_sheet.alias_mask import alias_values
from app.a3_judge.item_sheet.google_sheet import folder_id, shipper_folder
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.record import Record
from app.core.storage import drive, google_auth

DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
NOTICE = "이 시트는 프로그램이 씁니다. 여기서 고친 값은 다음 반영 때 덮어써집니다 — 수정은 프로그램 '만료 알림 › 실적 관리'에서."

# (머리글, Record 칸, 목록 칸인지). 칸이 None이면 계산 값(읽기만)
COLUMNS: list[tuple[str, str | None, bool]] = [
    ("실적접수번호", None, False),
    ("상태", None, False),
    ("해외제조업소 코드", "factory_code", False),
    ("해외제조업소 회사명", "factory_name", False),
    ("해외제조업소 주소", "factory_address", False),
    ("재질", "materials", True),
    ("재질 구분", "spec_class", False),
    ("품명", "product_names", True),
    ("실적 인정 모델", "products", True),
    ("신청일", "applied_on", False),
    ("승인일", "approved_on", False),
    ("만료일", None, False),
    ("서류검사 내역", None, False),
    ("메모", "memo", False),
]
HEADERS = [c[0] for c in COLUMNS]
STATUS_FILL = {"만료": "D9D9D9", "만료 임박": "FFE699"}


def sheet_title(shipper_id: str) -> str:
    return f"실적관리_{shipper_id}사"


def _cell(rec: Record, head: str, field: str | None, is_list: bool) -> str:
    if head == "실적접수번호":
        return rec.record_no
    if head == "상태":
        return rec.status
    if head == "만료일":
        return rec.expires_on or ""
    if head == "서류검사 내역":
        return ", ".join(f"{u.model}({u.kind})" for u in rec.uses if u.model)
    v = getattr(rec, field or "", "")
    if is_list:
        return ", ".join(v or [])
    return v or ""


def row_values(rec: Record) -> list[str]:
    return [_cell(rec, h, f, li) for h, f, li in COLUMNS]


def _records(shipper_id: str) -> list[Record]:
    recs = records.list_records(shipper_id)
    recs = records.attach_uses(recs, rows_service.list_history(shipper_id))
    # 유효 → 만료 임박 → 만료, 그 안에서 만료일 가까운 순
    rank = {"만료 임박": 0, "유효": 1, "만료": 2}
    return sorted(recs, key=lambda r: (rank.get(r.status, 3), r.expires_on or "9999", r.record_no))


def table(shipper_id: str) -> dict:
    """화면 표: {columns, editable(칸 이름 → Record 칸), rows: [{record_no, status, values}]}"""
    recs = _records(shipper_id)
    values = alias_values([row_values(r) for r in recs])
    return {
        "columns": HEADERS,
        "editable": {h: f for h, f, _ in COLUMNS if f},
        "list_columns": [h for h, f, li in COLUMNS if li],
        "rows": [
            {"record_no": r.record_no, "status": r.status, "values": v}
            for r, v in zip(recs, values, strict=True)
        ],
    }


def to_change(head: str, text: str) -> dict:
    """표 칸 하나의 글자 → records.update_record에 넘길 값. 고칠 수 없는 칸이면 오류."""
    hit = next((c for c in COLUMNS if c[0] == head), None)
    if not hit or not hit[1]:
        raise AppError("invalid_input", f"고칠 수 없는 칸: {head}")
    _, field, is_list = hit
    text = text.strip()
    if is_list:
        items = [x.strip() for x in text.replace("\n", ",").split(",") if x.strip()]
        if field == "materials":
            items = sorted(dict.fromkeys(items), key=lambda x: x)  # 재질은 가나다 순(RULES 11-4)
        return {field: items}
    if field in ("applied_on", "approved_on"):
        d = records.to_date(text) if text else None
        if text and not d:
            raise AppError("invalid_input", f"{head}은 YYYY-MM-DD로 적어 주세요: {text}")
        return {field: d.isoformat() if d else None}
    return {field: text}


def export_xlsx(shipper_id: str) -> tuple[str, bytes]:
    """화면 표와 같은 칸의 엑셀. 만료 행은 회색, 만료 임박은 노란색."""
    recs = _records(shipper_id)
    values = alias_values([row_values(r) for r in recs])
    wb = Workbook()
    ws = wb.active
    ws.title = "실적관리"
    ws.append(HEADERS)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDEBF7")
        c.alignment = Alignment(horizontal="center", vertical="center")
    for r, v in zip(recs, values, strict=True):
        ws.append(v)
        color = STATUS_FILL.get(r.status)
        if color:
            for c in ws[ws.max_row]:
                c.fill = PatternFill("solid", fgColor=color)
                if r.status == "만료":
                    c.font = Font(strike=True, color="808080")
    widths = [16, 10, 16, 28, 40, 30, 12, 16, 30, 12, 12, 12, 30, 30]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    for col in range(1, len(HEADERS) + 1):  # 번호·날짜가 숫자로 바뀌지 않게 글자로
        for row in range(2, ws.max_row + 1):
            ws.cell(row, col).number_format = "@"
    ws.freeze_panes = "B2"
    buf = io.BytesIO()
    wb.save(buf)
    name = f"실적관리_{shipper_id}사_{datetime.now():%Y%m%d}.xlsx"
    return name, buf.getvalue()


# ---- 구글 시트 ----


def _call(method: str, url: str, h: dict[str, str], **kw) -> dict:
    try:
        r = drive.google_request(method, url, split=False, headers=h, timeout=30, **kw)
    except httpx.HTTPError as e:
        raise AppError(
            "google_unreachable", f"구글에 접속하지 못했습니다: {type(e).__name__}", 502
        ) from None
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", "")
        except ValueError:
            msg = ""
        raise AppError("google_error", f"구글 오류 {r.status_code}: {msg}".strip(), 502)
    return r.json() if r.content else {}


def _cache_path():
    return get_settings().data_path / "record_sheets.json"


def _load() -> dict:
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _store(data: dict) -> None:
    p = _cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_or_create(shipper_id: str, folder: str, h: dict[str, str]) -> tuple[str, str]:
    hit = _load().get(shipper_id) or {}
    if hit.get("folder") == folder and hit.get("id"):
        try:
            got = _call(
                "GET",
                f"{DRIVE_FILES}/{hit['id']}",
                h,
                params={"supportsAllDrives": "true", "fields": "id,webViewLink,trashed"},
            )
            if not got.get("trashed"):
                return got["id"], got.get("webViewLink", "")
        except AppError:  # 지워졌거나 권한이 바뀜 → 다시 찾기
            pass
    title = sheet_title(shipper_id)
    q = f"name = '{title}' and '{folder}' in parents and mimeType = '{SHEET_MIME}' and trashed = false"
    found = _call(
        "GET",
        DRIVE_FILES,
        h,
        params={
            "q": q,
            "fields": "files(id,webViewLink)",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        },
    ).get("files", [])
    if found:
        sid, url = found[0]["id"], found[0].get("webViewLink", "")
    else:
        made = _call(
            "POST",
            DRIVE_FILES,
            h,
            params={"supportsAllDrives": "true", "fields": "id,webViewLink"},
            json={"name": title, "mimeType": SHEET_MIME, "parents": [folder]},
        )
        sid, url = made["id"], made.get("webViewLink", "")
    data = _load()
    data[shipper_id] = {"folder": folder, "id": sid, "url": url}
    _store(data)
    return sid, url


def sheet_values(values: list[list[str]], now: str) -> list[list[str]]:
    """1행 안내(반영 시각) · 2행 머리글 · 3행부터 실적."""
    return [[f"{NOTICE} (반영 {now})"], HEADERS, *values]


def _format(sid: str, h: dict[str, str], statuses: list[str]) -> None:
    gid = (
        _call("GET", f"{SHEETS_API}/{sid}", h, params={"fields": "sheets.properties.sheetId"})
        .get("sheets", [{}])[0]
        .get("properties", {})
        .get("sheetId", 0)
    )
    n = len(HEADERS)

    def rgb(hex_color: str) -> dict:
        return {
            k: int(hex_color[i : i + 2], 16) / 255
            for k, i in (("red", 0), ("green", 2), ("blue", 4))
        }

    def rng(r0: int, r1: int) -> dict:
        return {
            "sheetId": gid,
            "startRowIndex": r0,
            "endRowIndex": r1,
            "startColumnIndex": 0,
            "endColumnIndex": n,
        }

    reqs: list[dict] = [
        {
            "updateSheetProperties": {
                "properties": {"sheetId": gid, "gridProperties": {"frozenRowCount": 2}},
                "fields": "gridProperties.frozenRowCount",
            }
        },
        {  # 전체 바탕을 지운 뒤 머리글·상태 색
            "repeatCell": {
                "range": rng(2, 2 + max(len(statuses), 1) + 200),
                "cell": {"userEnteredFormat": {}},
                "fields": "userEnteredFormat",
            }
        },
        {
            "repeatCell": {
                "range": rng(1, 2),
                "cell": {
                    "userEnteredFormat": {
                        "backgroundColor": rgb("DDEBF7"),
                        "textFormat": {"bold": True},
                    }
                },
                "fields": "userEnteredFormat(backgroundColor,textFormat)",
            }
        },
    ]
    for i, st in enumerate(statuses):
        color = STATUS_FILL.get(st)
        if not color:
            continue
        fmt: dict = {"backgroundColor": rgb(color)}
        if st == "만료":
            fmt["textFormat"] = {"strikethrough": True}
        reqs.append(
            {
                "repeatCell": {
                    "range": rng(2 + i, 3 + i),
                    "cell": {"userEnteredFormat": fmt},
                    "fields": "userEnteredFormat(backgroundColor,textFormat)",
                }
            }
        )
    reqs.append(
        {
            "autoResizeDimensions": {
                "dimensions": {
                    "sheetId": gid,
                    "dimension": "COLUMNS",
                    "startIndex": 0,
                    "endIndex": n,
                }
            }
        }
    )
    _call("POST", f"{SHEETS_API}/{sid}:batchUpdate", h, json={"requests": reqs})


def sync(shipper_id: str) -> dict:
    """{ok, reason} 또는 {ok, title, url, rows, at, unchanged?}. 화주 실적 전체를 시트에 덮어쓴다."""
    root = folder_id()
    if not root:
        return {
            "ok": False,
            "reason": "결과물 드라이브 폴더(ITEM_SHEET_FOLDER_ID·DRIVE_WRITE_FOLDER_ID)가 .env에 없습니다.",
        }
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 로그인 필요(token.json 없음 또는 만료)."}
    recs = _records(shipper_id)
    values = alias_values([row_values(r) for r in recs])
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    folder = shipper_folder(root, shipper_id, h)
    sid, url = _find_or_create(shipper_id, folder, h)
    statuses = [r.status for r in recs]
    digest = hashlib.sha256(
        json.dumps([HEADERS, values, statuses], ensure_ascii=False).encode()
    ).hexdigest()
    out = {"ok": True, "title": sheet_title(shipper_id), "url": url, "rows": len(recs), "at": now}
    data = _load()
    if (data.get(shipper_id) or {}).get("digest") == digest:
        return {**out, "unchanged": True}
    _call("POST", f"{SHEETS_API}/{sid}/values/A1:ZZ:clear", h, json={})
    # 글자 그대로(RAW): 실적번호·날짜가 숫자·날짜로 바뀌지 않게
    _call(
        "PUT",
        f"{SHEETS_API}/{sid}/values/A1",
        h,
        params={"valueInputOption": "RAW"},
        json={"range": "A1", "majorDimension": "ROWS", "values": sheet_values(values, now)},
    )
    data = _load()
    data.setdefault(shipper_id, {})["digest"] = digest
    _store(data)
    try:  # 색·고정은 보기용이라 실패해도 값 반영은 성공
        _format(sid, h, statuses)
    except AppError:
        pass
    return out
