"""검역이력 → 구글 시트 자동 반영(화주별 시트 1개, 프로그램 → 시트 한 방향). 담당: LSY [신규] (12/01 팀 결정)

기업 요청(버튼 최소화·마지막 확인) → 탭 4 › 품목사항 내려받기의 최종 확인에서 수정, 고친 값은 결과물 드라이브의 시트에 버튼 없이 반영.
- 시트: '검역이력_{화주}사' 1개를 계속 덮어쓴다. 폴더 = DRIVE_WRITE_FOLDER_ID/{화주}/결과물/
  (결과물 드라이브. 기존 공유 드라이브는 읽기 전용이라 쓰지 않음). 폴더·시트 ID는 화면·로그·저장소에 내지 않는다.
- 모양: 1행 안내("프로그램이 씁니다 — 수정은 프로그램에서", 반영 시각), 2행 머리글(검역이력 26칸, 색상 화주는 재질 다음에 색상),
  3행부터 신고건 순서대로 행, 신고건 사이 빈 행 1개(기존 검역이력 시트와 같음). 값 = 확정 값(final) 우선, 없으면 프로그램 값.
- 한 방향: 시트에서 손으로 고친 값은 다음 반영 때 덮어쓴다(안내 행에 적음).
- 재질 칸 색(12/01, 원본 시트처럼): 재질 글자가 완전히 같으면 같은 색, 처음 나온 순서대로 7색을 돌려 씀(화면과 같은 규칙)
- 노란 칸(HS 결정 12/04 (가)): 이전 규칙 기간 행에서 규칙 버전 기록 때 비어 있던 칸. 나중에 유니패스·담당자가
  채워도(filled_after_period) 노란색을 남겨 '기록 때는 빈칸'이었음을 보인다. 지금 기간 행은 칠하지 않는다.
- 원본 파일·화주 실명은 쓰지 않는다(행 값은 검역이력 그대로, 화주 이름은 가명 'A사').
- 구글 로그인·폴더 없음 → 아무것도 쓰지 않고 이유만. 실패해도 내 PC 값(로컬 DB)은 그대로다.
"""

import hashlib
import json
import re
import threading
from datetime import datetime

from app.a1_history.arrival.service import COLS as ARRIVAL_COLS
from app.a1_history.rows.steps import REQUIRED_COLUMNS
from app.a3_judge.history_sheet import two_way
from app.a3_judge.history_sheet.two_way import ID_HEAD
from app.a3_judge.item_sheet.alias_mask import alias_values
from app.a3_judge.item_sheet.google_sheet import (
    DRIVE_FILES,
    SHEET_MIME,
    SHEETS_API,
    _call,
    folder_id,
    shipper_folder,
)
from app.a4_settings.engine.service import get_rules, split_by_period
from app.core.config import get_settings
from app.core.schema.history import (
    C_BL,
    C_MATERIAL,
    C_NAME_EN,
    C_NAME_KO,
    C_PRICE,
    C_PRICE_USD,
    C_RECORD,
    C_SPEC,
    COLOR_COLUMN,
    COLUMNS,
    HistoryRow,
)
from app.core.storage import google_auth, work_db, work_db_more

NOTICE = "이 시트는 프로그램이 씁니다. 여기서 고친 값은 다음 반영 때 덮어써집니다 — 수정은 프로그램 '4. 재질·실적 판단 › 품목사항 내려받기'에서."


def sheet_title(shipper_id: str) -> str:
    return f"검역이력_{shipper_id}사"


def columns_for(shipper_id: str) -> list[str]:
    cols = list(COLUMNS)
    if getattr(get_rules(shipper_id), "group_by_color", False):
        cols.insert(cols.index(C_MATERIAL) + 1, COLOR_COLUMN)
    return cols


# 가격 칸은 '600,000.00'처럼 천 단위 쉼표 + 소수 2자리(12/11 LSY: 4668.493846 같은 긴 소수 안 보이게)
MONEY_COLS = (C_PRICE, C_PRICE_USD)


def _text(row: HistoryRow, col: str) -> str:
    v = row.val(col)
    if v is None:
        return ""
    if col in MONEY_COLS and isinstance(v, int | float) and not isinstance(v, bool):
        return f"{v:,.2f}"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def layout(rows: list[HistoryRow], decl_order: list[list[str]]) -> list[HistoryRow | None]:
    """시트 3행부터의 순서(순수 함수): 행 또는 None(신고건 경계 빈 행). 신고건 밖 행은 맨 뒤."""
    by_id = {r.row_id: r for r in rows}
    out: list[HistoryRow | None] = []
    used: set[str] = set()
    for ids in decl_order:
        part = [by_id[i] for i in ids if i in by_id and i not in used]
        if not part:
            continue
        if out:
            out.append(None)  # 신고건 경계 = 빈 행
        for r in part:
            out.append(r)
            used.add(r.row_id)
    rest = [r for r in rows if r.row_id not in used]
    if rest:
        if out:
            out.append(None)
        out += rest
    return out


# 맨 앞 구분 열(12/04 기업 피드백): 같은 신고건 안에서 행마다 '다른 값'을 맨 앞에 한 번 더 보여 준다.
# 화주마다 다른 칸이 다르다(예: 모델명이 다르거나, 모델 없이 영문명·색상이 다르거나) → 화주 이름이 아니라
# '이 신고건 안에서 값이 갈리는 첫 칸'을 아래 순서로 고른다. 검역이력 26칸 이름·순서는 그대로, 그 앞에만 붙인다.
GROUP_COL = "구분(같은 신고건 안 차이)"
_MODEL = "모델"


def _diff_cols(color_col: str) -> list[str]:
    return [_MODEL, C_NAME_EN, color_col, C_NAME_KO, C_SPEC, C_RECORD, C_BL]


def _diff_value(r: HistoryRow, col: str) -> str:
    return (r.model or "").strip() if col == _MODEL else _text(r, col).strip()


DIFF_MAX = 2  # 차이 칸은 핵심 2개까지만 보인다(12/04 LSY)
SAME_LABEL = "모든 칸 같음(중복 행인지 확인)"


def group_labels(
    rows: list[HistoryRow], decl_order: list[list[str]], extra: list[str] | None = None
) -> dict[str, str]:
    """행 id → '칸 이름: 값'(순수 함수). 신고건에 행이 2개 이상일 때만, 값이 갈리는 첫 칸으로.
    숫자뿐인 모델(품목코드)은 사람이 읽기 어려워 이름·색상이 갈리지 않을 때만 쓴다."""
    by_id = {r.row_id: r for r in rows}
    out: dict[str, str] = {}
    for order in decl_order:
        part = [by_id[i] for i in order if i in by_id]
        if len(part) < 2:
            continue
        base = _diff_cols(COLOR_COLUMN)
        # 12/04: 주요 칸이 다 같으면 나머지 칸(입수·카톤 등)에서, 그래도 같으면 '모든 칸 같음'
        cols = base + [c for c in (extra or []) if c not in base and c != "비고"]
        vals = {c: [_diff_value(r, c) for r in part] for c in cols}
        numeric_model = all(v.isdigit() for v in vals[_MODEL] if v)
        # 12/04 LSY: 갈리는 칸 중 핵심 2개까지(A사·B사 같은 규칙). 숫자뿐인 모델은 다른 칸이 없을 때만
        picks = [c for c in cols if len(set(vals[c])) > 1 and not (c == _MODEL and numeric_model)]
        picks = picks[:DIFF_MAX] or ([_MODEL] if len(set(vals[_MODEL])) > 1 else [])
        if not picks:
            out.update({r.row_id: SAME_LABEL for r in part})
            continue
        for i, r in enumerate(part):
            out[r.row_id] = " · ".join(f"{c}: {vals[c][i] or '(빈 칸)'}" for c in picks)
    return out


def build_values(
    shipper_id: str, rows: list[HistoryRow], decl_order: list[list[str]], now: str
) -> list[list[str]]:
    """시트에 쓸 값(순수 함수). decl_order = 신고건마다 행 id 목록(순서대로). 신고건 밖 행은 맨 뒤.
    검역이력 칸(B/L Number가 맨 앞, 예전 시트와 같게) 뒤 맨 끝 열 = 같은 신고건 안 차이(GROUP_COL, 12/04)."""
    cols = columns_for(shipper_id)
    labels = group_labels(rows, decl_order, cols)
    out: list[list[str]] = [[f"{NOTICE} (마지막 반영 {now})"], [*cols, GROUP_COL]]
    out += [
        [] if r is None else [*(_text(r, c) for c in cols), labels.get(r.row_id, "")]
        for r in layout(rows, decl_order)
    ]
    return out


# 체크박스 열(12/04 LSY): 시트 A열 = 체크박스, 그다음 바로 B/L. '구분(같은 신고건 안 차이)'은 프로그램 화면에만(시트에는 안 씀).
# A1 체크박스 = '만들기' 스위치: 행을 체크하고 A1을 체크하면 프로그램이 체크한 행으로 품목사항 시트를 만들고 체크를 모두 푼다.
CHECK_HEAD = "체크"
# 맨 끝 숨긴 열 = 행 id(12/12 양방향: 시트에서 정렬·줄 이동해도 어느 행인지 안 섞이게). 비어 있으면 시트에서 추가한 행
TRIGGER_TEXT = (
    "품목사항 만들기: 행 왼쪽 칸을 체크한 뒤 A1 칸을 체크하면, 체크한 행으로 품목사항 시트를 만듭니다"
    "(신고건마다 1개, 프로그램이 켜져 있을 때 몇 초 안에). 만든 뒤 체크는 풀립니다."
)


def sheet_ids(rows: list[HistoryRow], decl_order: list[list[str]]) -> list[str]:
    """시트 3행부터 행 id(빈 행 = '')(순수 함수). 체크박스 → 행 찾기에 쓴다."""
    return ["" if r is None else r.row_id for r in layout(rows, decl_order)]


def sheet_values(
    values: list[list[str]], ids: list[str], checked: set[str] | None = None
) -> list[list[str | bool]]:
    """build_values 결과 → 시트용(순수 함수): 맨 앞 체크박스 열, 맨 끝 구분 열 뺌. checked = 체크를 남길 행 id."""
    keep = checked or set()
    out: list[list[str | bool]] = [
        [False, _stamp(values[0][0])],
        [CHECK_HEAD, *values[1][:-1], ID_HEAD],
    ]
    for i, v in enumerate(values[2:]):
        # 줄바꿈 없이 한 줄로 쭉(12/04 LSY: 비고 ⚠️ 여러 줄도 엑셀처럼 한 줄, 칸을 누르면 전체)
        out.append([] if not v else [ids[i] in keep, *(_one_line(x) for x in v[:-1]), ids[i]])
    return out


def _on(v: object) -> bool:
    return v is True or str(v).upper() == "TRUE"


def _one_line(text: str) -> str:
    return " ".join(str(text).split("\n")).strip() if "\n" in str(text) else text


def _stamp(notice_line: str) -> str:
    """B1 = 반영 시각이 맨 앞(12/04 LSY): '2026-12-04 15:00 반영 · 안내…'."""
    m = re.search(r"\(마지막 반영 ([^)]*)\)\s*$", notice_line)
    if not m:
        return notice_line
    return f"{m.group(1)} 반영 · {notice_line[: m.start()].strip()}"


def read_checks(col: list[object], ids: list[str]) -> tuple[bool, list[str]]:
    """시트 A열 값(1행부터) → (A1 체크됨, 체크한 행 id 목록)(순수 함수). TRUE만 체크로 본다."""
    trigger = bool(col) and _on(col[0])
    picked = [
        ids[i - 2] for i in range(2, len(col)) if i - 2 < len(ids) and ids[i - 2] and _on(col[i])
    ]
    return trigger, picked


def checkbox_requests(gid: int, sv: list[list[str | bool]]) -> list[dict]:
    """A열 체크박스 요청(순수 함수): 지난 체크박스 지우기 → A1 + 값 있는 행에만 체크박스(신고건 사이 빈 행은 없음)."""
    reqs: list[dict] = [
        {
            "setDataValidation": {
                "range": {
                    "sheetId": gid,
                    "startRowIndex": 0,
                    "startColumnIndex": 0,
                    "endColumnIndex": 1,
                }
            }
        }
    ]
    rule = {"condition": {"type": "BOOLEAN"}}
    rows = [i for i, v in enumerate(sv) if v and isinstance(v[0], bool)]
    start = None
    for k, i in enumerate(rows):
        start = i if start is None else start
        if k + 1 == len(rows) or rows[k + 1] != i + 1:
            reqs.append(
                {
                    "setDataValidation": {
                        "range": {
                            "sheetId": gid,
                            "startRowIndex": start,
                            "endRowIndex": i + 1,
                            "startColumnIndex": 0,
                            "endColumnIndex": 1,
                        },
                        "rule": rule,
                    }
                }
            )
            start = None
    # A1 체크박스 메모 = 쓰는 법(12/04 LSY)
    reqs.append(
        {
            "updateCells": {
                "range": {
                    "sheetId": gid,
                    "startRowIndex": 0,
                    "endRowIndex": 1,
                    "startColumnIndex": 0,
                    "endColumnIndex": 1,
                },
                "rows": [{"values": [{"note": TRIGGER_TEXT}]}],
                "fields": "note",
            }
        }
    )
    # 1행 안내는 옆 빈 칸으로 넘쳐 보이게(전체는 '잘라 보임'이라)
    reqs.append(
        {
            "repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": 1},
                "cell": {"userEnteredFormat": {"wrapStrategy": "OVERFLOW_CELL"}},
                "fields": "userEnteredFormat.wrapStrategy",
            }
        }
    )
    return reqs


# 이전 규칙 기간 행의 '기록 때 빈 칸' 노란색(HS 결정 12/04 (가)). 재질 색에는 노랑이 없다(12/08 뺌).
# 대상 칸 = 검역 리스트 필수 14칸 + 유니패스가 나중에 채우는 칸. 값이 나중에 채워져도(filled_after_period) 노란색 유지.
HIGHLIGHT_COLOR = "#ffff00"
HIGHLIGHT_COLUMNS: tuple[str, ...] = (
    *REQUIRED_COLUMNS,
    *(c for c, _attr in ARRIVAL_COLS if c not in REQUIRED_COLUMNS),
)


def highlight_cells(
    shipper_id: str, rows: list[HistoryRow], decl_order: list[list[str]], old_ids: set[str]
) -> list[tuple[int, int]]:
    """노란색 칸 [(시트 행 번호(0부터, 머리글 2줄 포함), 열 번호)](순수 함수).
    old_ids = 이전 규칙 기간 행(규칙 버전 기록에 들어간 기간). 지금 비어 있거나 기록 뒤에 채워진 칸."""
    cols = columns_for(shipper_id)
    out: list[tuple[int, int]] = []
    for i, r in enumerate(layout(rows, decl_order), start=2):
        if r is None or r.row_id not in old_ids:
            continue
        for j, c in enumerate(cols):
            if c in HIGHLIGHT_COLUMNS and (_text(r, c).strip() == "" or c in r.filled_after_period):
                out.append((i, j))
    return out


# 화면(frontend/components/judge/materialColors.ts)과 같은 7색(노랑·연한 하늘·분홍은 경고 칸과 겹쳐 뺌, 12/08): 연두·주황·보라·청록·자주·파랑·올리브
MATERIAL_COLORS = [
    "#d9ead3",
    "#fce5cd",
    "#d9d2e9",
    "#d0e0e3",
    "#ead1dc",
    "#c9daf8",
    "#e6e6c2",
]


def material_colors(values: list[list[str]], col: int) -> list[tuple[int, str]]:
    """시트 값(머리글 2줄 포함)에서 재질 칸 색: [(행 번호(0부터), 색)]. 빈 행·빈 재질은 색 없음."""
    order: dict[str, str] = {}
    out: list[tuple[int, str]] = []
    for i, row in enumerate(values[2:], start=2):
        v = row[col].strip() if len(row) > col else ""
        if not v:
            continue
        if v not in order:
            order[v] = MATERIAL_COLORS[len(order) % len(MATERIAL_COLORS)]
        out.append((i, order[v]))
    return out


def _rgb(hex_color: str) -> dict:
    h = hex_color.lstrip("#")
    return {k: int(h[i : i + 2], 16) / 255 for k, i in (("red", 0), ("green", 2), ("blue", 4))}


def _fill(gid: int, row: int, col: int, color: str | None) -> dict:
    rng = {
        "sheetId": gid,
        "startRowIndex": row,
        "startColumnIndex": col,
        "endColumnIndex": col + 1,
    }
    if color is not None:
        rng["endRowIndex"] = row + 1
    return {
        "repeatCell": {
            "range": rng,
            "cell": {"userEnteredFormat": {"backgroundColor": _rgb(color)} if color else {}},
            "fields": "userEnteredFormat.backgroundColor",
        }
    }


def paint_requests(
    gid: int, values: list[list[str]], col: int, highlights: list[tuple[int, int]]
) -> list[dict]:
    """색 요청(순수 함수): 지난 색 지우기(데이터 영역 전체) → 재질 7색 → 기록 때 빈 칸 노란색(맨 나중, 재질 색보다 우선)."""
    width = len(values[1]) if len(values) > 1 else col + 1
    reqs = [
        _fill(gid, 2, c, None) for c in range(width)
    ]  # 행이 줄거나 값이 바뀌어도 지난 색이 남지 않게
    reqs += [_fill(gid, row, col, color) for row, color in material_colors(values, col)]
    reqs += [_fill(gid, row, c, HIGHLIGHT_COLOR) for row, c in highlights]
    return reqs


def note_requests(gid: int, width: int, height: int, notes: list[tuple[int, int, str]]) -> list[dict]:
    """시트에서 고친 칸 메모(12/12 LSY: 색 대신 메모만) + 행 id 열 숨기기(순수 함수).
    지난 메모는 3행부터 지우고 다시 단다(행 순서가 바뀌면 메모가 다른 칸에 남지 않게)."""
    reqs: list[dict] = [
        {
            "updateCells": {
                "range": {"sheetId": gid, "startRowIndex": 2, "endRowIndex": max(height, 3),
                          "startColumnIndex": 0, "endColumnIndex": width},
                "fields": "note",
            }
        },
        {
            "updateDimensionProperties": {
                "range": {"sheetId": gid, "dimension": "COLUMNS",
                          "startIndex": width - 1, "endIndex": width},
                "properties": {"hiddenByUser": True},
                "fields": "hiddenByUser",
            }
        },
    ]  # fmt: skip
    for r, c, text in notes:
        reqs.append(
            {
                "updateCells": {
                    "range": {"sheetId": gid, "startRowIndex": r, "endRowIndex": r + 1,
                              "startColumnIndex": c, "endColumnIndex": c + 1},
                    "rows": [{"values": [{"note": text}]}],
                    "fields": "note",
                }
            }
        )  # fmt: skip
    return reqs


def sheet_notes(sheet: list[list[str | bool]], rows: list[HistoryRow]) -> list[tuple[int, int, str]]:
    """시트에서 고쳐 프로그램에 들어간 칸 → [(행, 열, 메모)] (순수 함수)."""
    by_id = {r.row_id: r for r in rows}
    head = [str(h) for h in sheet[1]] if len(sheet) > 1 else []
    out = []
    for i, v in enumerate(sheet[2:], start=2):
        row = by_id.get(str(v[-1])) if v else None
        if row is None:
            continue
        for j, col in enumerate(head[1:-1], start=1):
            if two_way.sheet_edited(row, col):
                ev = next(e for e in row.cells[col].evidence if e.ref == "sheet")
                out.append((i, j, ev.note.replace("MANUAL: ", "")))
    return out


def _paint(
    sid: str,
    values: list[list[str | bool]],
    col: int,
    highlights: list[tuple[int, int]],
    h: dict[str, str],
    notes: list[tuple[int, int, str]] | None = None,
) -> None:
    from app.a3_judge.item_sheet.fit import HISTORY_FILL, sheet_requests

    meta = _call("GET", f"{SHEETS_API}/{sid}", h, params={"fields": "sheets.properties.sheetId"})
    gid = meta["sheets"][0]["properties"]["sheetId"]
    # 모양(위아래 가운데·칸 너비, 1행 안내는 너비 계산에서 뺌) → 색 → 체크박스(12/04 LSY)
    reqs = sheet_requests(gid, values, skip_rows=1, header_row=1, fill_hex=HISTORY_FILL)
    reqs += paint_requests(gid, values, col, highlights)  # type: ignore[arg-type]
    reqs += checkbox_requests(gid, values)
    width = len(values[1]) if len(values) > 1 else 1
    reqs += note_requests(gid, width, len(values), notes or [])
    _call("POST", f"{SHEETS_API}/{sid}:batchUpdate", h, json={"requests": reqs})


def _cache_path():
    return get_settings().data_path / "history_sheets.json"


def _cached(shipper_id: str, folder: str) -> str:
    try:
        data = json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    hit = data.get(shipper_id) or {}
    return hit.get("id", "") if hit.get("folder") == folder else ""


def _remember(shipper_id: str, folder: str, sid: str, url: str) -> None:
    p = _cache_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[shipper_id] = {"folder": folder, "id": sid, "url": url}
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _last_digest(shipper_id: str, sid: str) -> str:
    try:
        hit = json.loads(_cache_path().read_text(encoding="utf-8")).get(shipper_id) or {}
    except (OSError, ValueError):
        return ""
    return hit.get("digest", "") if hit.get("id") == sid else ""


def _save_digest(
    shipper_id: str, sid: str, digest: str, ids: list[str] | None = None, base: dict | None = None
) -> None:
    p = _cache_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    hit = data.setdefault(shipper_id, {})
    if hit.get("id") == sid:
        hit["digest"] = digest
        if ids is not None:
            hit["ids"] = ids  # 시트 3행부터 행 id(체크박스 → 행 찾기)
        if base is not None:
            hit["base"] = base  # 마지막으로 맞춘 값(양방향 비교, 12/12)
        p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_or_create(shipper_id: str, folder: str, h: dict[str, str]) -> tuple[str, str]:
    sid = _cached(shipper_id, folder)
    if sid:
        try:
            got = _call(
                "GET",
                f"{DRIVE_FILES}/{sid}",
                h,
                params={"supportsAllDrives": "true", "fields": "id,webViewLink,trashed"},
            )
            if not got.get("trashed"):
                return got["id"], got.get("webViewLink", "")
        except Exception:  # noqa: BLE001 — 지워졌거나 권한이 바뀜 → 다시 찾기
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
    _remember(shipper_id, folder, sid, url)
    return sid, url


def _saved(shipper_id: str) -> dict:
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8")).get(shipper_id) or {}
    except (OSError, ValueError):
        return {}


def _make_from_checks(shipper_id: str, picked: list[str]) -> tuple[int, list[str]]:
    """체크한 행 → 신고건마다 품목사항 시트. (만든 수, 못 만든 이유들)."""
    from app.a3_judge.item_sheet.google_sheet import create_item_sheet
    from app.core.errors import AppError

    decls = work_db_more.list_declarations(shipper_id)
    by_decl: dict[str, list[str]] = {}
    outside = 0
    for rid in picked:
        d = next((d for d in decls if rid in d.row_ids), None)
        if d is None:
            outside += 1
        else:
            by_decl.setdefault(d.declaration_id, []).append(rid)
    made, why = 0, []
    order = {d.declaration_id: n for n, d in enumerate(decls, start=1)}
    for did, ids in by_decl.items():
        try:
            out = create_item_sheet(shipper_id, did, ids)
        except AppError as e:
            out = {"ok": False, "reason": e.message}
        if out.get("ok"):
            made += 1
        else:
            why.append(f"신고건{order.get(did, 0):02d}: {out.get('reason', '')}")
    if outside:
        why.append(f"신고건에 묶이지 않은 행 {outside}개는 건너뜀")
    return made, why


def _checks(shipper_id: str, sid: str, h: dict[str, str]) -> dict:
    """시트 A열을 읽어 A1이 체크됐으면 품목사항을 만들고 체크를 모두 푼다.
    {trigger, made, failed, keep(체크를 남길 행 id)}. A1이 안 눌렸으면 행 체크는 그대로 남긴다."""
    ids = _saved(shipper_id).get("ids") or []
    got = _call(
        "GET",
        f"{SHEETS_API}/{sid}/values/A1:A",
        h,
        params={"valueRenderOption": "UNFORMATTED_VALUE", "majorDimension": "COLUMNS"},
    )
    col = (got.get("values") or [[]])[0]
    trigger, picked = read_checks(col, ids)
    if not trigger:
        return {"trigger": False, "made": 0, "failed": [], "keep": set(picked)}
    made, why = _make_from_checks(shipper_id, picked) if picked else (0, ["체크한 행이 없습니다"])
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    msg = f"{now} 품목사항 {made}건 만듦" + (f" / 못 만듦: {' / '.join(why)}" if why else "")
    data = [
        {"range": "A1", "values": [[False]]},
        {"range": "B1", "values": [[f"{msg} · {NOTICE}"]]},
    ]
    data += [{"range": f"A{i + 1}", "values": [[False]]} for i in range(2, len(col)) if _on(col[i])]
    _call(
        "POST",
        f"{SHEETS_API}/{sid}/values:batchUpdate",
        h,
        json={"valueInputOption": "RAW", "data": data},
    )
    return {"trigger": True, "made": made, "failed": why, "keep": set()}


_LOCK = threading.Lock()  # 시트 맞추기는 한 번에 하나만(겹쳐 돌면 같은 행을 두 번 추가할 수 있음)


def _program_sheet(shipper_id: str) -> tuple[list[HistoryRow], list[list[str]], list[str], list[list[str | bool]]]:
    rows = work_db.list_rows(shipper_id)
    order = [d.row_ids for d in work_db_more.list_declarations(shipper_id)]
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    values = alias_values(build_values(shipper_id, rows, order, now))  # 화주명은 별칭(A사·B사)으로만
    ids = sheet_ids(rows, order)
    return rows, order, ids, sheet_values(values, ids)


def _pull(shipper_id: str, sid: str, h: dict[str, str]) -> dict:
    """시트에서 사람이 고친 것 → 프로그램(양방향, 12/12). {edits, conflicts, added, deleted, skipped} 또는 {}."""
    base = _saved(shipper_id).get("base")
    if not base:
        return {}  # 처음(아직 맞춘 적 없음): 가져올 것 없음
    got = _call(
        "GET", f"{SHEETS_API}/{sid}/values/A2:ZZ", h, params={"valueRenderOption": "FORMATTED_VALUE"}
    )
    now_rows = two_way.base_of(_program_sheet(shipper_id)[3])["rows"]
    d = two_way.diff(base, got.get("values") or [], now_rows)
    n = two_way.apply(shipper_id, d)
    if d.get("too_many_deleted"):
        n["too_many_deleted"] = d["too_many_deleted"]
    return n


def _changed(n: dict) -> bool:
    return any(n.get(k) for k in ("edits", "conflicts", "added", "deleted"))


def process_checks(shipper_id: str) -> dict:
    """화면이 몇 초마다 부른다(12/04 LSY): 시트에서 A1이 체크됐으면 품목사항을 만든다. {ok, trigger, made, failed} 또는 {ok, reason}."""
    h = google_auth.headers()
    sid = _saved(shipper_id).get("id", "")
    if not h or not sid:
        return {"ok": False, "reason": "아직 검역이력 시트가 없거나 구글 로그인이 필요합니다."}
    out = _checks(shipper_id, sid, h)
    pulled: dict = {}
    if _LOCK.acquire(blocking=False):  # 다른 맞추기가 돌고 있으면 이번엔 건너뜀
        try:
            pulled = _pull(shipper_id, sid, h)
            if _changed(pulled):  # 가져온 값을 반영해 시트를 다시 씀(메모·맞춘 값 갱신)
                _sync_locked(shipper_id, sid, _saved(shipper_id).get("url", ""), h, pulled)
        except Exception:  # noqa: BLE001 — 시트 읽기 실패: 다음에 다시
            pass
        finally:
            _LOCK.release()
    return {
        "ok": True,
        "trigger": out["trigger"],
        "made": out["made"],
        "failed": out["failed"],
        "pulled": pulled,
    }


def sync(shipper_id: str) -> dict:
    """{ok, reason} 또는 {ok, title, url, rows, at}. 화주의 검역이력 전체를 시트에 덮어쓴다."""
    from app.core.config import ON_VERCEL

    # 배포(Vercel)의 DB는 임시(/tmp)라 그 값으로 덮으면 실제 시트가 지워진다(HS 12/13)
    if ON_VERCEL:
        return {"ok": False, "reason": "배포 사이트에서는 시트에 반영하지 않습니다(PC 프로그램에서만 반영)."}
    folder = folder_id()
    if not folder:
        return {
            "ok": False,
            "reason": "결과물 드라이브 폴더(DRIVE_WRITE_FOLDER_ID)가 .env에 없습니다.",
        }
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 로그인 필요(token.json 없음 또는 만료)."}
    folder = shipper_folder(
        folder, shipper_id, h
    )  # 화주 폴더(A·B) 안, 품목사항 시트와 같은 곳(12/01)
    sid, url = _find_or_create(shipper_id, folder, h)
    with _LOCK:
        return _sync_locked(shipper_id, sid, url, h)


def _sync_locked(
    shipper_id: str, sid: str, url: str, h: dict[str, str], pulled: dict | None = None
) -> dict:
    # 양방향(12/12): 쓰기 전에 시트에서 사람이 고친 것부터 가져온다(안 그러면 덮어써 사라짐).
    # pulled가 오면 방금 가져온 것 → 다시 가져오지 않는다(시트에서 추가한 행이 두 번 들어가지 않게)
    if pulled is None:
        try:
            pulled = _pull(shipper_id, sid, h)
        except Exception:  # noqa: BLE001 — 읽기 실패: 이번엔 쓰기만(맞춘 값은 그대로라 다음에 다시 비교)
            pulled = {}
    rows = work_db.list_rows(shipper_id)
    order = [d.row_ids for d in work_db_more.list_declarations(shipper_id)]
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    values = alias_values(
        build_values(shipper_id, rows, order, now)
    )  # 화주명은 별칭(A사·B사)으로만
    # 시트 체크박스 먼저(12/04 LSY): A1이 눌렸으면 품목사항 만들고 체크 풀기, 아니면 행 체크를 덮어쓴 뒤에도 남긴다
    try:
        keep = _checks(shipper_id, sid, h)["keep"]
    except Exception:  # noqa: BLE001 — 처음 만든 시트·읽기 실패: 체크 없이 계속
        keep = set()
    ids = sheet_ids(rows, order)
    sheet = sheet_values(values, ids, keep)
    _cur, old = split_by_period(shipper_id, [r for r in rows if not r.manual])
    # 시트 열 = 체크박스 1칸 + 검역이력 칸 → 열 번호 +1
    highlights = [
        (r, c + 1) for r, c in highlight_cells(shipper_id, rows, order, {r.row_id for r in old})
    ]
    # 바뀐 게 있을 때만 쓴다(처음 한 번은 씀, 12/01): 안내 행(시각)을 뺀 값 + 노란 칸으로 비교
    digest = hashlib.sha256(
        json.dumps([sheet[1:], highlights], ensure_ascii=False).encode("utf-8")
    ).hexdigest()
    if _last_digest(shipper_id, sid) == digest:
        return {
            "ok": True,
            "title": sheet_title(shipper_id),
            "url": url,
            "rows": len(rows),
            "at": now,
            "unchanged": True,
        }
    _call("POST", f"{SHEETS_API}/{sid}/values/A1:ZZ:clear", h, json={})
    # 글자 그대로(RAW): 화물관리번호 앞자리 0 보존, 수식 실행 안 함
    _call(
        "PUT",
        f"{SHEETS_API}/{sid}/values/A1",
        h,
        params={"valueInputOption": "RAW"},
        json={"range": "A1", "majorDimension": "ROWS", "values": sheet},
    )
    _save_digest(shipper_id, sid, digest, ids, two_way.base_of(sheet))
    try:  # 색·체크박스·모양·메모는 보기용이라 실패해도 값 반영은 성공으로 둔다
        _paint(sid, sheet, sheet[1].index(C_MATERIAL), highlights, h, sheet_notes(sheet, rows))
    except Exception:  # noqa: BLE001
        pass
    return {
        "ok": True,
        "title": sheet_title(shipper_id),
        "url": url,
        "rows": len(rows),
        "at": now,
        "pulled": pulled,
    }


def history_xlsx(shipper_id: str) -> bytes:
    """검토용 전체 엑셀(LSY 12/11): 검역이력 전체(구글 시트와 같은 값·순서, 신고건 사이 빈 행)를 xlsx 1장으로."""
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font

    rows = work_db.list_rows(shipper_id)
    order = [d.row_ids for d in work_db_more.list_declarations(shipper_id)]
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    values = alias_values(build_values(shipper_id, rows, order, now))  # 화주명은 별칭만
    wb = Workbook()
    ws = wb.active
    ws.title = "검역이력"
    for line in values:
        ws.append(list(line))
    for cell in ws[2]:
        cell.font = Font(bold=True)
    ws.freeze_panes = "A3"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def sheet_link(shipper_id: str) -> dict:
    """검역이력 시트 주소 + 최종 수정 시각(드라이브 기준: 프로그램이 썼든 사람이 시트에서 고쳤든, 12/11 LSY).
    시각을 못 읽어도(드라이브 미연결) 주소는 돌려준다."""
    saved = _saved(shipper_id)
    url, sid = saved.get("url", ""), saved.get("id", "")
    modified = ""
    if sid:
        try:
            meta = _call(
                "GET",
                f"https://www.googleapis.com/drive/v3/files/{sid}",
                google_auth.headers(),
                params={"fields": "modifiedTime", "supportsAllDrives": "true"},
            )
            t = datetime.fromisoformat(str(meta.get("modifiedTime", "")).replace("Z", "+00:00"))
            modified = t.astimezone().strftime("%Y-%m-%d %H:%M")
        except Exception:  # noqa: BLE001 — 시각은 참고용
            modified = ""
    return {"ok": bool(url), "url": url, "modified": modified}
