"""검역이력 → 구글 시트 자동 반영(화주별 시트 1개, 프로그램 → 시트 한 방향). 담당: LSY [신규] (12/01 팀 결정)

기업 요청(버튼 최소화·마지막 확인) → 탭 4 › 품목사항 내려받기의 최종 확인에서 수정, 고친 값은 결과물 드라이브의 시트에 버튼 없이 반영.
- 시트: '검역이력_{화주}사' 1개를 계속 덮어쓴다. 폴더 = ITEM_SHEET_FOLDER_ID → 없으면 DRIVE_WRITE_FOLDER_ID
  (결과물 드라이브. 기존 공유 드라이브는 읽기 전용이라 쓰지 않음). 폴더·시트 ID는 화면·로그·저장소에 내지 않는다.
- 모양: 1행 안내("프로그램이 씁니다 — 수정은 프로그램에서", 반영 시각), 2행 머리글(검역이력 26칸, 색상 화주는 재질 다음에 색상),
  3행부터 신고건 순서대로 행, 신고건 사이 빈 행 1개(기존 검역이력 시트와 같음). 값 = 확정 값(final) 우선, 없으면 프로그램 값.
- 한 방향: 시트에서 손으로 고친 값은 다음 반영 때 덮어쓴다(안내 행에 적음).
- 재질 칸 색(12/01, 원본 시트처럼): 재질 글자가 완전히 같으면 같은 색, 처음 나온 순서대로 10색을 돌려 씀(화면과 같은 규칙)
- 노란 칸(HS 결정 12/04 (가)): 이전 규칙 기간 행에서 규칙 버전 기록 때 비어 있던 칸. 나중에 유니패스·담당자가
  채워도(filled_after_period) 노란색을 남겨 '기록 때는 빈칸'이었음을 보인다. 지금 기간 행은 칠하지 않는다.
- 원본 파일·화주 실명은 쓰지 않는다(행 값은 검역이력 그대로, 화주 이름은 가명 'A사').
- 구글 로그인·폴더 없음 → 아무것도 쓰지 않고 이유만. 실패해도 내 PC 값(로컬 DB)은 그대로다.
"""

import hashlib
import json
from datetime import datetime

from app.a1_history.arrival.service import COLS as ARRIVAL_COLS
from app.a1_history.rows.steps import REQUIRED_COLUMNS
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


def _text(row: HistoryRow, col: str) -> str:
    v = row.val(col)
    if v is None:
        return ""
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


# 이전 규칙 기간 행의 '기록 때 빈 칸' 노란색(HS 결정 12/04 (가)). 재질 10색의 연노랑(#fff2cc)과 구분되는 진한 노랑.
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


# 화면(frontend/components/judge/materialColors.ts)과 같은 10색: 연두·노랑·하늘·분홍·주황·보라·청록·자주·파랑·올리브
MATERIAL_COLORS = [
    "#d9ead3",
    "#fff2cc",
    "#cfe2f3",
    "#f4cccc",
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
    """색 요청(순수 함수): 지난 색 지우기(데이터 영역 전체) → 재질 10색 → 기록 때 빈 칸 노란색(맨 나중, 재질 색보다 우선)."""
    width = len(values[1]) if len(values) > 1 else col + 1
    reqs = [
        _fill(gid, 2, c, None) for c in range(width)
    ]  # 행이 줄거나 값이 바뀌어도 지난 색이 남지 않게
    reqs += [_fill(gid, row, col, color) for row, color in material_colors(values, col)]
    reqs += [_fill(gid, row, c, HIGHLIGHT_COLOR) for row, c in highlights]
    return reqs


def _paint(
    sid: str,
    values: list[list[str]],
    col: int,
    highlights: list[tuple[int, int]],
    h: dict[str, str],
) -> None:
    meta = _call("GET", f"{SHEETS_API}/{sid}", h, params={"fields": "sheets.properties.sheetId"})
    gid = meta["sheets"][0]["properties"]["sheetId"]
    reqs = paint_requests(gid, values, col, highlights)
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


def _save_digest(shipper_id: str, sid: str, digest: str) -> None:
    p = _cache_path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    hit = data.setdefault(shipper_id, {})
    if hit.get("id") == sid:
        hit["digest"] = digest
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


def sync(shipper_id: str) -> dict:
    """{ok, reason} 또는 {ok, title, url, rows, at}. 화주의 검역이력 전체를 시트에 덮어쓴다."""
    folder = folder_id()
    if not folder:
        return {
            "ok": False,
            "reason": "결과물 드라이브 폴더(ITEM_SHEET_FOLDER_ID·DRIVE_WRITE_FOLDER_ID)가 .env에 없습니다.",
        }
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 로그인 필요(token.json 없음 또는 만료)."}
    rows = work_db.list_rows(shipper_id)
    order = [d.row_ids for d in work_db_more.list_declarations(shipper_id)]
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    values = alias_values(
        build_values(shipper_id, rows, order, now)
    )  # 화주명은 별칭(A사·B사)으로만
    folder = shipper_folder(
        folder, shipper_id, h
    )  # 화주 폴더(A·B) 안, 품목사항 시트와 같은 곳(12/01)
    sid, url = _find_or_create(shipper_id, folder, h)
    _cur, old = split_by_period(shipper_id, [r for r in rows if not r.manual])
    # highlight_cells 열 번호 = 검역이력 칸 기준 = 시트 열 번호(구분 열은 맨 끝, 12/04)
    highlights = highlight_cells(shipper_id, rows, order, {r.row_id for r in old})
    # 바뀐 게 있을 때만 쓴다(처음 한 번은 씀, 12/01): 안내 행(시각)을 뺀 값 + 노란 칸으로 비교
    digest = hashlib.sha256(
        json.dumps([values[1:], highlights], ensure_ascii=False).encode("utf-8")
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
        json={"range": "A1", "majorDimension": "ROWS", "values": values},
    )
    _save_digest(shipper_id, sid, digest)
    try:  # 색은 보기용이라 실패해도 값 반영은 성공으로 둔다
        _paint(sid, values, values[1].index(C_MATERIAL), highlights, h)
    except Exception:  # noqa: BLE001
        pass
    return {"ok": True, "title": sheet_title(shipper_id), "url": url, "rows": len(rows), "at": now}
