"""실적 관리 표(엑셀처럼) · xlsx 내려받기 · 구글 시트 자동 반영. 담당: KHS [신규] A2-2 (HS 요청 12/07)

- 모양(HS 요청 12/07, 회사 실적관리 시트와 같게): 해외제조업소별로 크게 나누고 → 그 안에서 재질별로 작게 나누고
  → 재질 묶음마다 머리글(제품명·검체 재질·부품·색상·실적접수번호·신청일·승인일·만료일·비고) → 실적 줄(최신 승인일이 위)
  → 묶음 사이 빈 줄. 화면·머리글 포함 복사·xlsx·구글 시트가 모두 같은 lines()를 쓴다.
- 실적접수번호(실적의 열쇠, 검역이력·알림 기록과 이어짐) 말고는 모두 고칠 수 있다(12/07 HS 요청).
  제품명=실적 인정 모델, 검체 재질·부품·색상=시험성적서 검체(sample_parts), 비고=메모.
  만료일은 승인일 + 설정 연수로 계산하므로, 만료일을 고치면 승인일을 그만큼 거꾸로 맞춘다.
- 구글 시트: 결과물 드라이브 화주 폴더(검역이력 시트와 같은 곳)에 '실적관리_{화주}사' 1개, 한 방향(프로그램 → 시트).
  값이 그대로면 다시 쓰지 않는다. 폴더 ID는 .env에만(공개 저장소). 화주명은 별칭(A사·B사)으로만.
- 구글 로그인·폴더가 없으면 아무것도 만들지 않고 이유만 돌려준다.
"""

import hashlib
import io
import json
import re
from datetime import date, datetime

import httpx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.a2_registry.records import service as records
from app.a3_judge.item_sheet.alias_mask import alias_values
from app.a3_judge.item_sheet.google_sheet import folder_id, shipper_folder
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.record import Record, SamplePart
from app.core.storage import drive, google_auth

DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
NOTICE = "이 시트는 프로그램이 씁니다. 여기서 고친 값은 다음 반영 때 덮어써집니다 — 수정은 프로그램 '만료 알림 › 실적 관리'에서."
NO_NAME = "(제품명 없음)"

# (머리글, 고칠 때 바꾸는 값, 목록 칸인지). 값이 None이면 읽기만
#  sample_parts:<칸> = 검체(여러 개)의 재질·부품·색상, expires = 만료일 → 승인일 거꾸로 계산
COLUMNS: list[tuple[str, str | None, bool]] = [
    ("제품명", "products", True),
    ("검체 재질", "sample_parts:material", True),
    ("부품", "sample_parts:part", True),
    ("색상", "sample_parts:color", True),
    ("실적접수번호", None, False),
    ("신청일", "applied_on", False),
    ("승인일", "approved_on", False),
    ("만료일", "expires", False),
    ("비고", "memo", False),
]
HEADERS = [c[0] for c in COLUMNS]
# 비어 있으면 화면·엑셀·구글 시트에 빨간 '확인 필요'(근거를 못 찾은 칸, 채우기는 fill.py). HS 12/07
NEED_HEADS = ("검체 재질", "부품", "색상", "신청일")
NEED_TEXT = "확인 필요"
NEED_COLOR = "D64545"  # 빨간 글씨(HS 요청 12/07, 화면 tokens.mismatch와 같은 색)
# 시험성적서 기준 단위 태그(LSY PR #58: 부위 뒤 '[단위 µg/cm2 | 납 8]', 재질 구분 짐작용). 표에는 숨기고, 부품을 고쳐도 지키게 한다
UNIT_TAG = re.compile(r"\s*\[단위[^\]]*\]")
# 재질 띠 색(재질마다 돌려 씀) · 만료 임박 만료일 칸 · 만료 줄
BAND_COLORS = ["FFE699", "F4CCCC", "D9EAD3", "CFE2F3", "D9D2E9", "FCE5CD"]
HEAD_FILL = "CCCCCC"
SOON_FILL = "F6B26B"
EXPIRED_FILL = "EFEFEF"


def sheet_title(shipper_id: str) -> str:
    return f"실적관리_{shipper_id}사"


def _uniq(items: list[str]) -> str:
    return ", ".join(dict.fromkeys(x.strip() for x in items if x and x.strip()))


def _cell(rec: Record, head: str) -> str:
    parts = rec.sample_parts
    if head == "제품명":
        return _uniq(rec.products) or _uniq(rec.product_names) or NO_NAME
    if head == "검체 재질":
        return _uniq([p.material for p in parts if "검체" not in p.material])
    if head == "부품":
        return _uniq([UNIT_TAG.sub("", p.part) for p in parts])
    if head == "색상":
        return _uniq([p.color for p in parts])
    if head == "실적접수번호":
        return rec.record_no
    if head == "신청일":
        return rec.applied_on or ""
    if head == "승인일":
        return rec.approved_on or ""
    if head == "만료일":
        return rec.expires_on or ""
    if head == "비고":
        return rec.memo or ""
    return ""


def row_values(rec: Record) -> list[str]:
    return [_cell(rec, h) for h in HEADERS]


def factory_label(rec: Record) -> str:
    name, code = rec.factory_name.strip(), rec.factory_code.strip()
    if name and code:
        return f"{name} ({code})"
    return name or code or "해외제조업소 확인 필요"


def material_label(rec: Record) -> str:
    return ", ".join(rec.materials) or "재질 확인 필요"


def _newest(rec: Record) -> str:
    return rec.approved_on or rec.applied_on or ""


def grouped(recs: list[Record]) -> list[dict]:
    """[{factory, materials: [{material, spec, records: [Record…]}]}]. 업소·재질은 이름 순, 재질 안은 최신 승인일이 위."""
    by_f: dict[str, dict[str, list[Record]]] = {}
    for r in recs:
        by_f.setdefault(factory_label(r), {}).setdefault(material_label(r), []).append(r)
    out = []
    for f in sorted(by_f):
        mats = []
        for m in sorted(by_f[f]):
            rs = sorted(by_f[f][m], key=lambda r: (_newest(r), r.record_no), reverse=True)
            spec = _uniq([r.spec_class for r in rs])
            mats.append({"material": m, "spec": spec, "records": rs})
        out.append({"factory": f, "materials": mats})
    return out


def lines(recs: list[Record]) -> list[dict]:
    """화면·복사·엑셀·구글 시트가 같이 쓰는 줄 목록.
    kind: factory(업소 이름) · material(■ 재질 띠, spec=규격 구분) · header(머리글) · row(실적) · blank(묶음 사이)."""
    out: list[dict] = []
    band = 0
    for gi, g in enumerate(grouped(recs)):
        if gi:
            out.append({"kind": "blank"})
        out.append({"kind": "factory", "text": g["factory"]})
        for mi, m in enumerate(g["materials"]):
            if mi:
                out.append({"kind": "blank"})
            out.append(
                {
                    "kind": "material",
                    "text": f"■ {m['material']}",
                    "spec": f"규격 구분: {m['spec']}" if m["spec"] else "",
                    "color": BAND_COLORS[band % len(BAND_COLORS)],
                }
            )
            band += 1
            out.append({"kind": "header", "values": HEADERS})
            for r in m["records"]:
                vals = row_values(r)
                need = [i for i, h in enumerate(HEADERS) if h in NEED_HEADS and not vals[i]]
                out.append(
                    {
                        "kind": "row",
                        "record_no": r.record_no,
                        "status": r.status,
                        "values": vals,
                        "need": need,  # 빈 칸 중 '확인 필요'로 보일 칸 번호
                    }
                )
    return _mask(out)


def _mask(ls: list[dict]) -> list[dict]:
    """화주명은 별칭(A사·B사)으로만(칸 글자 전체 한 번에)."""
    flat = [[x.get("text", ""), x.get("spec", ""), *x.get("values", [])] for x in ls]
    masked = alias_values(flat)
    for x, m in zip(ls, masked, strict=True):
        if "text" in x:
            x["text"] = m[0]
        if "spec" in x:
            x["spec"] = m[1]
        if "values" in x and x["kind"] == "row":
            x["values"] = m[2:]
    return ls


def plain_rows(ls: list[dict]) -> list[list[str]]:
    """복사·시트용 2차원 값. 재질 띠의 규격 구분은 맨 끝 칸에."""
    n = len(HEADERS)
    out: list[list[str]] = []
    for x in ls:
        k = x["kind"]
        if k == "blank":
            out.append([""] * n)
        elif k == "factory":
            out.append([x["text"]] + [""] * (n - 1))
        elif k == "material":
            out.append([x["text"]] + [""] * (n - 2) + [x["spec"]])
        else:
            out.append(list(x["values"]))
    return out


def _records(shipper_id: str) -> list[Record]:
    return records.list_records(shipper_id)


def table(shipper_id: str) -> dict:
    """화면 표: {columns, editable(칸 이름 → Record 칸), list_columns, lines, counts}"""
    recs = _records(shipper_id)
    counts = {"all": len(recs)}
    for st in ("유효", "만료 임박", "만료"):
        counts[st] = sum(1 for r in recs if r.status == st)
    return {
        "columns": HEADERS,
        "editable": {h: f for h, f, _ in COLUMNS if f},
        "list_columns": [h for h, f, li in COLUMNS if li],
        "lines": lines(recs),
        "counts": counts,
    }


def _items(text: str) -> list[str]:
    return list(dict.fromkeys(x.strip() for x in text.replace("\n", ",").split(",") if x.strip()))


def _set_part(p: SamplePart, attr: str, value: str) -> None:
    """부품을 고칠 때는 숨긴 단위 태그를 그대로 붙여 둔다(재질 구분 짐작이 사라지지 않게)."""
    if attr == "part":
        tag = "".join(UNIT_TAG.findall(p.part)).strip()
        value = f"{UNIT_TAG.sub('', value).strip()} {tag}".strip()
    setattr(p, attr, value)


def _parts_change(rec: Record | None, attr: str, text: str) -> dict:
    """검체 칸 고치기: 값 1개면 모든 검체에, 여러 개면 검체 순서대로(모자라면 검체를 늘림). 비우면 그 칸만 비움."""
    parts = [p.model_copy() for p in (rec.sample_parts if rec else [])]
    items = _items(text)
    if len(items) <= 1:
        if not parts and items:
            parts = [SamplePart()]
        for p in parts:
            _set_part(p, attr, items[0] if items else "")
    else:
        while len(parts) < len(items):
            parts.append(SamplePart())
        for i, p in enumerate(parts):
            _set_part(p, attr, items[i] if i < len(items) else "")
    return {"sample_parts": parts}


def _date(head: str, text: str) -> date | None:
    d = records.to_date(text) if text else None
    if text and not d:
        raise AppError("invalid_input", f"{head}은 YYYY-MM-DD로 적어 주세요: {text}")
    return d


def to_change(head: str, text: str, rec: Record | None = None) -> dict:
    """표 칸 하나의 글자 → records.update_record에 넘길 값. 고칠 수 없는 칸이면 오류.
    rec: 지금 실적(검체 칸은 기존 검체 위에 고친다)."""
    hit = next((c for c in COLUMNS if c[0] == head), None)
    if not hit or not hit[1]:
        raise AppError("invalid_input", f"고칠 수 없는 칸: {head}")
    _, field, is_list = hit
    text = text.strip()
    if field.startswith("sample_parts:"):
        return _parts_change(rec, field.split(":", 1)[1], text)
    if field == "expires":
        # 만료일 = 승인일 + 설정 연수(RECORD_VALID_YEARS) → 승인일 = 만료일 - 연수. 근거·연수는 records.service 주석
        d = _date(head, text)
        if not d:
            return {"approved_on": None}
        y = get_settings().record_valid_years
        try:
            back = d.replace(year=d.year - y)
        except ValueError:  # 2월 29일
            back = d.replace(year=d.year - y, day=28)
        return {"approved_on": back.isoformat()}
    if is_list:
        if text == NO_NAME:
            text = ""
        return {field: _items(text)}
    if field in ("applied_on", "approved_on"):
        d = _date(head, text)
        return {field: d.isoformat() if d else None}
    return {field: text}


def export_xlsx(shipper_id: str) -> tuple[str, bytes]:
    """회사 실적관리 시트 모양: 업소 → ■ 재질 띠 → 머리글 → 실적(최신이 위) → 빈 줄."""
    ls = lines(_records(shipper_id))
    n = len(HEADERS)
    wb = Workbook()
    ws = wb.active
    ws.title = "실적관리"
    thin = Side(style="thin", color="000000")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    exp = HEADERS.index("만료일") + 1
    for i, x in enumerate(ls, start=1):
        k = x["kind"]
        if k == "factory":
            ws.cell(i, 1, x["text"]).font = Font(bold=True, size=11)
        elif k == "material":
            ws.cell(i, 1, x["text"]).font = Font(bold=True, size=12)
            if x["spec"]:
                c = ws.cell(i, n, x["spec"])
                c.font = Font(italic=True)
                c.alignment = Alignment(horizontal="right")
            for col in range(1, n + 1):
                ws.cell(i, col).fill = PatternFill("solid", fgColor=x["color"])
                ws.cell(i, col).border = Border(top=thin, bottom=thin)
        elif k == "header":
            for col, h in enumerate(HEADERS, start=1):
                c = ws.cell(i, col, h)
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor=HEAD_FILL)
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.border = box
        elif k == "row":
            need = set(x.get("need", []))
            for col, v in enumerate(x["values"], start=1):
                c = ws.cell(i, col, v or (NEED_TEXT if col - 1 in need else v))
                c.number_format = "@"  # 번호·날짜가 숫자로 바뀌지 않게
                c.border = box
                c.alignment = Alignment(vertical="center", wrap_text=True)
                if col - 1 in need:
                    c.font = Font(bold=True, color=NEED_COLOR)
                if x["status"] == "만료":
                    c.fill = PatternFill("solid", fgColor=EXPIRED_FILL)
                    c.font = Font(strike=True, color="808080")
            if x["status"] == "만료 임박":
                c = ws.cell(i, exp)
                c.fill = PatternFill("solid", fgColor=SOON_FILL)
                c.font = Font(bold=True)
    for i, w in enumerate([34, 16, 18, 22, 16, 12, 12, 12, 24], start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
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


def sheet_values(ls: list[dict], now: str) -> list[list[str]]:
    """1행 안내(반영 시각) · 2행 빈 줄 · 3행부터 lines()."""
    rows = plain_rows(ls)
    for x, row in zip(ls, rows, strict=True):
        for i in x.get("need", []):
            row[i] = row[i] or NEED_TEXT
    return [[f"{NOTICE} (반영 {now})"], [""], *rows]


TOP = 2  # 시트에서 lines()가 시작하는 행(0부터)


def _format(sid: str, h: dict[str, str], ls: list[dict]) -> None:
    gid = (
        _call("GET", f"{SHEETS_API}/{sid}", h, params={"fields": "sheets.properties.sheetId"})
        .get("sheets", [{}])[0]
        .get("properties", {})
        .get("sheetId", 0)
    )
    n = len(HEADERS)
    exp = HEADERS.index("만료일")

    def rgb(hex_color: str) -> dict:
        return {
            k: int(hex_color[i : i + 2], 16) / 255
            for k, i in (("red", 0), ("green", 2), ("blue", 4))
        }

    def rng(r: int, c0: int = 0, c1: int = n) -> dict:
        return {
            "sheetId": gid,
            "startRowIndex": TOP + r,
            "endRowIndex": TOP + r + 1,
            "startColumnIndex": c0,
            "endColumnIndex": c1,
        }

    def fmt(r: int, f: dict, fields: str, c0: int = 0, c1: int = n) -> dict:
        return {
            "repeatCell": {
                "range": rng(r, c0, c1),
                "cell": {"userEnteredFormat": f},
                "fields": f"userEnteredFormat({fields})",
            }
        }

    solid = {"style": "SOLID"}
    reqs: list[dict] = [
        {  # 전체 모양·테두리 지우기
            "repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": TOP + len(ls) + 300},
                "cell": {"userEnteredFormat": {}},
                "fields": "userEnteredFormat",
            }
        },
        {
            "updateBorders": {
                "range": {
                    "sheetId": gid,
                    "startRowIndex": 0,
                    "endRowIndex": TOP + len(ls) + 300,
                    "startColumnIndex": 0,
                    "endColumnIndex": n,
                },
                "top": {"style": "NONE"},
                "bottom": {"style": "NONE"},
                "left": {"style": "NONE"},
                "right": {"style": "NONE"},
                "innerHorizontal": {"style": "NONE"},
                "innerVertical": {"style": "NONE"},
            }
        },
    ]
    for r, x in enumerate(ls):
        k = x["kind"]
        if k == "factory":
            reqs.append(fmt(r, {"textFormat": {"bold": True}}, "textFormat", 0, 1))
        elif k == "material":
            reqs.append(
                fmt(
                    r,
                    {"backgroundColor": rgb(x["color"]), "textFormat": {"bold": True}},
                    "backgroundColor,textFormat",
                )
            )
            reqs.append(
                fmt(
                    r,
                    {"textFormat": {"italic": True}, "horizontalAlignment": "RIGHT"},
                    "textFormat,horizontalAlignment",
                    n - 1,
                    n,
                )
            )
        elif k == "header":
            reqs.append(
                fmt(
                    r,
                    {
                        "backgroundColor": rgb(HEAD_FILL),
                        "textFormat": {"bold": True},
                        "horizontalAlignment": "CENTER",
                    },
                    "backgroundColor,textFormat,horizontalAlignment",
                )
            )
        elif k == "row":
            if x["status"] == "만료":
                reqs.append(
                    fmt(
                        r,
                        {
                            "backgroundColor": rgb(EXPIRED_FILL),
                            "textFormat": {"strikethrough": True},
                        },
                        "backgroundColor,textFormat",
                    )
                )
            elif x["status"] == "만료 임박":
                reqs.append(
                    fmt(
                        r,
                        {"backgroundColor": rgb(SOON_FILL), "textFormat": {"bold": True}},
                        "backgroundColor,textFormat",
                        exp,
                        exp + 1,
                    )
                )
            for c in x.get("need", []):
                reqs.append(
                    fmt(
                        r,
                        {"textFormat": {"bold": True, "foregroundColor": rgb(NEED_COLOR)}},
                        "textFormat",
                        c,
                        c + 1,
                    )
                )
        if k in ("header", "row"):
            reqs.append(
                {
                    "updateBorders": {
                        "range": rng(r),
                        "top": solid,
                        "bottom": solid,
                        "left": solid,
                        "right": solid,
                        "innerVertical": solid,
                    }
                }
            )
    reqs.append(
        {
            "updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS", "startIndex": 0, "endIndex": n},
                "properties": {"pixelSize": 140},
                "fields": "pixelSize",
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
    ls = lines(recs)
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    folder = shipper_folder(root, shipper_id, h)
    sid, url = _find_or_create(shipper_id, folder, h)
    digest = hashlib.sha256(json.dumps(ls, ensure_ascii=False).encode()).hexdigest()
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
        json={"range": "A1", "majorDimension": "ROWS", "values": sheet_values(ls, now)},
    )
    data = _load()
    data.setdefault(shipper_id, {})["digest"] = digest
    _store(data)
    try:  # 색·테두리는 보기용이라 실패해도 값 반영은 성공
        _format(sid, h, ls)
    except AppError:
        pass
    return out
