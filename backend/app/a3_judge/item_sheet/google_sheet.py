"""품목사항 → 구글 시트로 새로 만들기(신고건 1건 = 시트 1개). 담당: LSY [신규] A3-5 (시연 피드백 11/28 3-2)

- 엑셀 파일과 같은 값(build_item_sheet)을 공유 드라이브 폴더에 새 구글 시트로 만든다. 기존 파일은 건드리지 않는다.
- 시트 이름: 품목사항_{화주}사_신고건{번호}_{모선}_{제조업소 코드}_{YYYYMMDD} (LSY 11/28, 모선·제조업소 12/04).
- 12/01: 엑셀을 받을 때 자동으로 부른다(팀원·회사가 드라이브에서 품목사항 확인). 파일이 쌓이지 않게 **같은 신고건은
  같은 시트를 덮어쓴다**(신고건 id → 시트 id를 DATA_DIR/item_sheets.json에 기억, 이름은 오늘 날짜로 바꿈).
  지워졌으면 새로 만든다.
- 12/08: 화주 폴더 안 결과물 폴더에 넣는다 — DRIVE_WRITE_FOLDER_ID/{화주}/결과물/. 없으면 만든다(검역이력·실적 시트도 같은 폴더).
- 12/09: 화주 폴더 = 기업 설정에 연결된 폴더(shipper_folder 설명). 연결 폴더 안 '결과물'을 쓴다.
- 맨 위 폴더: .env의 DRIVE_WRITE_FOLDER_ID(쓰기용 드라이브, 11/30 읽기/쓰기 분리).
  폴더 ID는 공개 저장소라 .env에만.
- 로그인·토큰은 core/storage/google_auth의 공개 함수만 쓴다. core/storage/sheets.py(공통, KHS)는 고치지 않는다.
- 구글 로그인 없음·폴더 ID 없음 → 아무것도 만들지 않고 이유만 돌려준다.
"""

import json
from datetime import date

import httpx

from app.a3_judge.item_sheet.alias_mask import alias_values
from app.a3_judge.item_sheet.build import FORM_HEADERS, build_item_sheet
from app.a3_judge.item_sheet.bulk import _declarations, _safe, check
from app.a3_judge.item_sheet.period_rules import PeriodRules
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive, google_auth

DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
FOLDER_ENV = "DRIVE_WRITE_FOLDER_ID"
RESULT_DIR = (
    "결과물"  # 화주 폴더 안 결과물 폴더(12/08 LSY 드라이브 통합안: 검역이력·실적·품목사항 시트)
)


def folder_id() -> str:
    """맨 위 폴더: DRIVE_WRITE_FOLDER_ID(쓰기용 드라이브, 11/30). 값은 화면·로그에 내지 않는다.
    ITEM_SHEET_FOLDER_ID는 12/08 통합으로 없앴다 — 결과물은 <화주>/결과물/에 둔다."""
    return (get_settings().drive_write_folder_id or "").strip()


FOLDER_MIME = "application/vnd.google-apps.folder"
_shipper_folders: dict[tuple[str, str], str] = {}


def shipper_folder(root: str, shipper_id: str, h: dict[str, str]) -> str:
    """결과물 폴더 id(품목사항·검역이력·실적 시트 공용). 지우지 않는다.
    12/09(사용자 승인): 기업 설정에 연결된 화주 폴더 안 '결과물' — A4 drive_folders.base_child 공개 함수
    (저장된 연결 우선, 없으면 A사 → A기업 → A, 겹치면 고르지 않음). C기업에 연결된 화주는 C기업/결과물이고 C사 폴더를
    따로 만들지 않는다. 화주 폴더 없음·이름 겹침·로그인·권한·통신 오류는 AppError로 멈춘다(다른 곳에 만들지 않음).
    접수 폴더가 쓰기용 연습 드라이브가 아닐 때(read_only_drive)만 예전처럼 root/<A사>/결과물/ (12/08 통합안)."""
    from app.a4_settings.drive_folders.service import base_child, folder_id_for

    key = (root, shipper_id, folder_id_for(shipper_id) or "")  # 연결이 바뀌면 다시 찾는다
    if key in _shipper_folders:
        return _shipper_folders[key]
    try:
        fid = base_child(shipper_id, RESULT_DIR, h)
    except AppError as e:
        if e.code != "read_only_drive":
            raise
        from app.a3_judge.model_docs.service import shipper_folder_name

        parent = _child_folder(root, shipper_folder_name(shipper_id), h)
        fid = _child_folder(parent, RESULT_DIR, h)
    _shipper_folders[key] = fid
    return fid


def _find_folder(root: str, name: str, h: dict[str, str]) -> str:
    q = f"name = '{name}' and '{root}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false"
    params = {
        "q": q,
        "fields": "files(id)",
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    found = _call("GET", DRIVE_FILES, h, params=params).get("files", [])
    return found[0]["id"] if found else ""


def _child_folder(root: str, name: str, h: dict[str, str]) -> str:
    """root 아래 이름이 name인 폴더 id. 없으면 만든다."""
    return (
        _find_folder(root, name, h)
        or _call(
            "POST",
            DRIVE_FILES,
            h,
            params={"supportsAllDrives": "true", "fields": "id"},
            json={"name": name, "mimeType": FOLDER_MIME, "parents": [root]},
        )["id"]
    )


def sheet_title(
    shipper_id: str, number: int, on: date | None = None, vessel: str = "", factory: str = ""
) -> str:
    """품목사항_A사_신고건3_<모선>_<제조업소 코드>_YYYYMMDD (LSY 12/04: 신고용 ZIP 엑셀 이름과 같은 순서 + 날짜).
    모선·제조업소가 없으면 그 부분은 뺀다."""
    mid = "".join(f"_{_safe(x)}" for x in (vessel.replace("모선명:", ""), factory) if x.strip())
    return f"품목사항_{shipper_id}사_신고건{number}{mid}_{(on or date.today()):%Y%m%d}"


def _call(method: str, url: str, headers: dict[str, str], **kw) -> dict:
    try:
        r = drive.google_request(
            method, url, split=False, headers=headers, timeout=30, **kw
        )  # 한도면 재시도(12/03)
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
    return r.json()


def create_item_sheet(
    shipper_id: str,
    declaration_id: str,
    row_ids: list[str] | None = None,
    user_token: str | None = None,
    rules: PeriodRules | None = None,
) -> dict:
    """{ok, reason} 또는 {ok, title, url, rows}. 검사에 걸린 신고건(한 신고건 아님·실적 없음)은 만들지 않는다.
    row_ids: 검역이력에서 체크한 행만(12/04, 같은 신고건 안). 비우면 신고건 전체."""
    item = next(
        (x for x in _declarations(shipper_id) if x[1].declaration_id == declaration_id), None
    )
    if not item:
        raise AppError("not_found", "신고건이 없습니다.", 404)
    number, decl, rows = item
    if row_ids:
        rows = [r for r in rows if r.row_id in set(row_ids)]
        if not rows:
            raise AppError("bad_rows", "고른 행이 이 신고건에 없습니다.", 400)
    reasons = check(rules or PeriodRules(shipper_id, user_token), rows, decl)  # 당시 규칙(12/04)
    if reasons:
        return {"ok": False, "reason": "품목사항을 만들 수 없는 신고건: " + " / ".join(reasons)}
    folder = folder_id()
    if not folder:
        return {
            "ok": False,
            "reason": f"{FOLDER_ENV}·DRIVE_WRITE_FOLDER_ID가 .env에 없습니다(품목사항 시트를 만들 연습용 드라이브 폴더).",
        }
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 로그인 필요(token.json 없음 또는 만료)."}
    # 제목도 공유용이라 별칭으로 한 번 더 가린다(제조업소 칸에 이름이 들어간 경우 대비)
    title = alias_values(
        [
            [
                sheet_title(
                    shipper_id, number, vessel=decl.key.vessel_key, factory=decl.key.factory_code
                )
            ]
        ]
    )[0][0]
    # 화주명은 별칭(A사·B사)으로만(공유용 시트, 12/01). 유니패스용 신고 엑셀은 원래 값 그대로
    values = alias_values([list(FORM_HEADERS), *build_item_sheet(rows).rows])
    folder = shipper_folder(folder, shipper_id, h)
    sid, url = _reuse(declaration_id, folder, title, h)
    if sid:
        _call("POST", f"{SHEETS_API}/{sid}/values/A1:ZZ:clear", h, json={})
    else:
        made = _call(
            "POST",
            DRIVE_FILES,
            h,
            params={"supportsAllDrives": "true", "fields": "id,webViewLink"},
            json={"name": title, "mimeType": SHEET_MIME, "parents": [folder]},
        )
        sid, url = made["id"], made.get("webViewLink", "")
        _remember(declaration_id, folder, sid, url)
    # 글자 그대로(RAW): 화물관리번호 앞자리 0 보존, 수식 실행 안 함
    _call(
        "PUT",
        f"{SHEETS_API}/{sid}/values/A1",
        h,
        params={"valueInputOption": "RAW"},
        json={"range": "A1", "majorDimension": "ROWS", "values": values},
    )
    try:  # 위아래 가운데·칸 너비 = 내용(12/04 LSY). 보기용이라 실패해도 만든 것으로 둔다
        from app.a3_judge.item_sheet.fit import sheet_requests

        meta = _call(
            "GET", f"{SHEETS_API}/{sid}", h, params={"fields": "sheets.properties.sheetId"}
        )
        gid = meta["sheets"][0]["properties"]["sheetId"]
        reqs = sheet_requests(gid, values, header_row=0)
        _call("POST", f"{SHEETS_API}/{sid}:batchUpdate", h, json={"requests": reqs})
    except Exception:  # noqa: BLE001
        pass
    try:
        mark_stale(shipper_id, h)
    except AppError:
        pass
    return {"ok": True, "title": title, "url": url, "rows": len(values) - 1}


STALE_PREFIX = "(전) "


def mark_stale(shipper_id: str, h: dict[str, str]) -> int:
    """신고건이 합쳐지거나 나뉘어 더는 없는 신고건의 품목사항 시트 이름 앞에 '(전) '을 붙인다(12/01 LSY).
    지우지 않는다. 한 번 붙인 시트는 다시 건드리지 않는다. 붙인 개수를 돌려준다."""
    live = {d.declaration_id for _n, d, _r in _declarations(shipper_id)}
    data = _load_cache()
    n = 0
    for did, hit in data.items():
        if not did.startswith(f"{shipper_id}-") or did in live or hit.get("stale"):
            continue
        try:
            got = _call(
                "GET",
                f"{DRIVE_FILES}/{hit['id']}",
                h,
                params={"supportsAllDrives": "true", "fields": "name,trashed"},
            )
            if not got.get("trashed") and not str(got.get("name", "")).startswith(STALE_PREFIX):
                _call(
                    "PATCH",
                    f"{DRIVE_FILES}/{hit['id']}",
                    h,
                    params={"supportsAllDrives": "true", "fields": "id"},
                    json={"name": STALE_PREFIX + str(got.get("name", ""))},
                )
                n += 1
        except AppError:
            pass  # 지워졌거나 권한이 바뀜 — 표시만 못 할 뿐
        hit["stale"] = True
    p = _cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return n


def create_item_sheets(
    shipper_id: str, declaration_ids: list[str], user_token: str | None = None
) -> dict:
    """여러 신고건(엑셀 ZIP을 받을 때). 하나가 실패해도 나머지는 계속. {ok, made, failed:[{id, reason}]}"""
    made, failed = 0, []
    rules = PeriodRules(shipper_id, user_token)
    for did in declaration_ids:
        try:
            out = create_item_sheet(shipper_id, did, rules=rules)
        except AppError as e:
            out = {"ok": False, "reason": e.message}
        if out.get("ok"):
            made += 1
        else:
            failed.append({"declaration_id": did, "reason": out.get("reason", "")})
    h = google_auth.headers()
    if h and made:
        try:
            mark_stale(shipper_id, h)  # 없어진 신고건 시트에 '(전)'
        except AppError:
            pass
    return {"ok": not failed, "made": made, "failed": failed}


def _cache_path():
    return get_settings().data_path / "item_sheets.json"


def _load_cache() -> dict:
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _remember(declaration_id: str, folder: str, sid: str, url: str) -> None:
    data = _load_cache()
    data[declaration_id] = {"folder": folder, "id": sid, "url": url}
    p = _cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _reuse(declaration_id: str, folder: str, title: str, h: dict[str, str]) -> tuple[str, str]:
    """전에 만든 이 신고건의 시트가 아직 있으면 (id, url) — 이름은 오늘 날짜로 바꾼다. 없으면 ('', '')."""
    hit = _load_cache().get(declaration_id) or {}
    if not hit.get("id") or hit.get("folder") != folder:
        return "", ""
    try:
        got = _call(
            "PATCH",
            f"{DRIVE_FILES}/{hit['id']}",
            h,
            params={"supportsAllDrives": "true", "fields": "id,webViewLink,trashed"},
            json={"name": title},
        )
    except AppError:
        return "", ""  # 지워졌거나 권한이 바뀜 → 새로 만든다
    if got.get("trashed"):
        return "", ""
    return got["id"], got.get("webViewLink", hit.get("url", ""))
