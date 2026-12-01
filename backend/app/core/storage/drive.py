"""구글 드라이브: 업로드 사본 저장, 처리완료 이동(지우기 대신 이동). 담당: KHS (A0-1, A1-5, A2-4) · 읽기/쓰기 분리 LSY(11/30)

읽기/쓰기 분리(11/30): 기존 공유 드라이브(DRIVE_INBOX·SHIPPING·LAW_FOLDER_ID)는 **읽기 전용**(프로그램 계정 뷰어).
쓰기(폴더 만들기·업로드·이동)는 전부 **DRIVE_WRITE_FOLDER_ID(연습용 드라이브)** 안에서만 한다. 비어 있으면 쓰지 않는다.

폴더 ID는 .env(DRIVE_INBOX_FOLDER_ID)에만 둔다(공개 저장소). token.json이 없으면 아무것도 하지 않고
{"ok": False, "reason": ...}를 돌려준다 → 화면에 "드라이브 연동 꺼짐"만 보인다. 로컬 사본은 항상 DATA_DIR에 있다.
폴더 구조(RULES 11-1): {화주}/{B/L} {모델} 외/, {화주}/재질 시험성적서/, 처리완료/{화주}/, 확인 필요/
"""

import json
import mimetypes
from pathlib import Path

import httpx

from app.core.config import get_settings
from app.core.storage import google_auth

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id&supportsAllDrives=true"
FOLDER_MIME = "application/vnd.google-apps.folder"
# 공유 드라이브(팀 KITA 협업 폴더) 항목도 보이게 하는 조회 옵션
ALL_DRIVES = {"supportsAllDrives": "true", "includeItemsFromAllDrives": "true"}


def status() -> dict:
    s = get_settings()
    if not s.drive_inbox_folder_id:
        return {"ok": False, "reason": "DRIVE_INBOX_FOLDER_ID 없음"}
    if not google_auth.configured():
        return {"ok": False, "reason": "token.json 없음(구글 로그인 필요)"}
    return {"ok": True, "reason": ""}


def practice_name(name: str) -> str:
    """프로그램이 드라이브에 새로 만드는 폴더·파일 이름 앞에 '(AX 연습용) '을 붙인다(HS 요청 12/01 —
    기존 실무 자료와 구별). 이미 붙어 있으면 그대로. 접두어는 설정값(DRIVE_NEW_NAME_PREFIX)."""
    prefix = get_settings().drive_new_name_prefix
    return name if not prefix or name.startswith(prefix) else f"{prefix}{name}"


def _find_either(name: str, parent: str, h: dict[str, str]) -> str | None:
    """'(AX 연습용) 이름' 폴더를 먼저, 없으면 예전에 접두어 없이 만든 '이름' 폴더를 찾는다(새로 만들지 않음·이름 안 바꿈)."""
    return find_child(practice_name(name), parent, h) or find_child(name, parent, h)


def _find_or_create(name: str, parent: str, h: dict[str, str]) -> str:
    found = _find_either(name, parent, h)
    if found:
        return found
    r = httpx.post(
        API,
        params={"fields": "id", "supportsAllDrives": "true"},  # 연습용 드라이브가 공유 드라이브여도
        json={"name": practice_name(name), "mimeType": FOLDER_MIME, "parents": [parent]},
        headers=h,
        timeout=30,
    )
    r.raise_for_status()
    return r.json()["id"]


def write_status() -> dict:
    """쓰기 가능 여부. 쓰기 폴더(연습용 드라이브)가 없으면 쓰지 않는다(읽기 전용 드라이브 보호)."""
    if not get_settings().drive_write_folder_id:
        return {
            "ok": False,
            "reason": "DRIVE_WRITE_FOLDER_ID 없음(쓰기용 연습 드라이브 미설정) — 드라이브에 쓰지 않음",
        }
    if not google_auth.configured():
        return {"ok": False, "reason": "token.json 없음(구글 로그인 필요)"}
    return {"ok": True, "reason": ""}


def folder_path(parts: list[str]) -> str | None:
    """쓰기 폴더(연습용 드라이브) 아래 parts 경로의 폴더 id(없으면 만든다). 쓰기 불가면 None.
    읽기 전용 드라이브(접수·선적서류·법령 폴더)에는 절대 만들지 않는다(11/30)."""
    h = google_auth.headers()
    if not h or not write_status()["ok"]:
        return None
    parent = get_settings().drive_write_folder_id
    for p in parts:
        parent = _find_or_create(p, parent, h)
    return parent


def _find_path(parts: list[str], h: dict[str, str]) -> str | None:
    """쓰기 폴더 아래 parts 경로를 만들지 않고 찾기만."""
    parent: str | None = get_settings().drive_write_folder_id
    for p in parts:
        parent = _find_either(p, parent, h) if parent else None
    return parent


def upload(local: Path, name: str, parts: list[str]) -> dict:
    """로컬 파일 → 쓰기 폴더(연습용 드라이브)의 parts 폴더. {"ok", "file_id"|"reason"}"""
    st = write_status()
    if not st["ok"]:
        return st
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 토큰 갱신 실패"}
    try:
        parent = folder_path(parts)
        name = practice_name(name)  # 새로 올리는 파일 이름에도 접두어(HS 요청 12/01)
        meta = json.dumps({"name": name, "parents": [parent]})
        mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
        files = {
            "metadata": ("metadata", meta, "application/json; charset=UTF-8"),
            "file": (name, local.read_bytes(), mime),
        }
        r = httpx.post(UPLOAD, files=files, headers=h, timeout=120)
        r.raise_for_status()
        return {"ok": True, "file_id": r.json()["id"]}
    except httpx.HTTPError as e:
        return {"ok": False, "reason": f"드라이브 저장 실패({type(e).__name__})"}


def move_folder(name_parts: list[str], to_parts: list[str]) -> dict:
    """폴더 이동(처리완료). 지우지 않는다. 쓰기 폴더(연습용 드라이브) 안에서만 옮긴다 —
    옮길 폴더를 새로 만들지 않고 찾기만(없으면 이유). 읽기 전용 드라이브의 폴더는 옮기지 않는다(11/30)."""
    st = write_status()
    if not st["ok"]:
        return st
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 토큰 갱신 실패"}
    try:
        src = _find_path(name_parts, h)
        if not src:
            return {"ok": False, "reason": "쓰기 폴더(연습용 드라이브)에 옮길 폴더 없음"}
        cur = (
            _find_path(name_parts[:-1], h)
            if len(name_parts) > 1
            else get_settings().drive_write_folder_id
        )
        dst = folder_path(to_parts)
        r = httpx.patch(
            f"{API}/{src}",
            params={
                "addParents": dst,
                "removeParents": cur,
                "fields": "id",
                "supportsAllDrives": "true",
            },
            headers=h,
            timeout=30,
        )
        r.raise_for_status()
        return {"ok": True, "file_id": src}
    except httpx.HTTPError as e:
        return {"ok": False, "reason": f"드라이브 이동 실패({type(e).__name__})"}


# ── 접수 폴더 자동 처리(inbox, 로직 점검 반영 11/25) ─────────────────────────
INBOX_NEW = "새 서류"  # {접수 폴더}/{화주}/새 서류/{B/L 폴더}/ 에 서류를 넣으면 가져온다
INBOX_DONE = "가져옴"  # 가져온 B/L 폴더는 {화주}/가져옴/ 으로 옮긴다(지우지 않음)


def list_children(folder_id: str, h: dict[str, str]) -> list[dict]:
    """폴더 안 항목 [{id, name, mimeType}] (휴지통 제외)."""
    r = httpx.get(
        API,
        params={
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": "files(id,name,mimeType)",
            "pageSize": 200,
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        },
        headers=h,
        timeout=30,
    )
    r.raise_for_status()
    return list(r.json().get("files", []))


def download(file_id: str, h: dict[str, str]) -> bytes:
    r = httpx.get(
        f"{API}/{file_id}",
        params={"alt": "media", "supportsAllDrives": "true"},
        headers=h,
        timeout=120,
    )
    r.raise_for_status()
    return r.content


def find_child(name: str, parent: str, h: dict[str, str]) -> str | None:
    """parent 안에서 이름이 name인 폴더 id. 없으면 None(만들지 않는다 — 목록 보기는 읽기만)."""
    safe = name.replace("'", "\\'")
    q = f"name = '{safe}' and '{parent}' in parents and mimeType = '{FOLDER_MIME}' and trashed = false"
    r = httpx.get(API, params={"q": q, "fields": "files(id)", **ALL_DRIVES}, headers=h, timeout=30)
    r.raise_for_status()
    files = r.json().get("files", [])
    return files[0]["id"] if files else None


def inbox_folders(shipper_id: str) -> tuple[list[tuple[str, list[tuple[str, bytes]]]], str]:
    """{화주}/새 서류/ 아래 B/L 폴더마다 (폴더 이름, [(파일 이름, 바이트)]). 연결 안 되면 ([], 이유).
    폴더가 없으면 만들지 않고 빈 목록(11/28: 목록 보기가 드라이브에 폴더를 만들던 것 고침)."""
    st = status()
    if not st["ok"]:
        return [], f"드라이브 미연결: {st['reason']}"
    h = google_auth.headers()
    if not h:
        return [], "드라이브 미연결: 구글 토큰 갱신 실패"
    try:
        root = get_settings().drive_inbox_folder_id
        # 실제 화주 폴더 이름은 'A기업'(공유 드라이브 지도 11/28), 예전 코드는 'A' → 둘 다 찾아본다
        top = find_child(f"{shipper_id}기업", root, h) or find_child(shipper_id, root, h)
        new_id = find_child(INBOX_NEW, top, h) if top else None
        if not new_id:
            return [], ""
        out: list[tuple[str, list[tuple[str, bytes]]]] = []
        for f in list_children(new_id, h):
            if f.get("mimeType") != FOLDER_MIME:
                continue
            files = [
                (c["name"], download(c["id"], h))
                for c in list_children(f["id"], h)
                if c.get("mimeType") != FOLDER_MIME
            ]
            if files:
                out.append((f["name"], files))
        return out, ""
    except httpx.HTTPError as e:
        return [], f"드라이브 읽기 실패({type(e).__name__})"


# ── 검역 리스트 ① [구글 드라이브에서 고르기] (HS 요청 11/28): 읽기만 한다(폴더를 만들거나 옮기지 않음) ──
# 팀 폴더는 공유 드라이브(KITA 협업 폴더)에 있다 → 목록·받기마다 공유 드라이브 항목을 포함하라고 알려야 보인다.
# 실제 선적서류 위치(팀 '공유 드라이브 지도' 11/28): 선적서류 공유/{A기업|B기업}/{1,2,3…} (폴더 1개 = 선적 1건).
SHIPPING_FOLDER_NAME = "선적서류 공유"
_found: dict[str, str] = {}
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOC_EXTS = (".pdf", ".xlsx", ".xlsm", ".xls", ".csv", ".jpg", ".jpeg", ".png")
# 선적서류가 아닌 폴더(법령·회사 프로그램·성적서 등)는 들어가지 않는다
SKIP_FOLDER_WORDS = (
    "법령",
    "SAMC_CUSTOMS",
    "검역 데이터",
    "성적서",
    "프로그램",
    "가져옴",
    "처리완료",
)
MAX_FOLDERS = 150  # 한 번 훑을 때 여는 폴더 수 상한(드라이브 API 호출 수 제한)
MAX_DEPTH = 4


def shipping_folder_id(h: dict[str, str] | None = None) -> str:
    """선적서류 공유 폴더 id: .env DRIVE_SHIPPING_FOLDER_ID → 없으면 이름으로 찾기(읽기만, 한 번 찾으면 기억)."""
    s = get_settings()
    if s.drive_shipping_folder_id:
        return s.drive_shipping_folder_id
    if "shipping" in _found:
        return _found["shipping"]
    h = h or google_auth.headers()
    if not h:
        return ""
    q = f"name = '{SHIPPING_FOLDER_NAME}' and mimeType = '{FOLDER_MIME}' and trashed = false"
    try:
        r = httpx.get(
            API,
            params={"q": q, "fields": "files(id)", "corpora": "allDrives", **ALL_DRIVES},
            headers=h,
            timeout=30,
        )
        r.raise_for_status()
    except httpx.HTTPError:
        return ""
    files = r.json().get("files", [])
    if files:
        _found["shipping"] = files[0]["id"]
    return _found.get("shipping", "")


def roots() -> list[tuple[str, str, str]]:
    """[(키, 화면 이름, 폴더 id)] — 찾은 것만. 선적서류 공유(먼저), 서류 접수 폴더.
    검역 데이터(STUDENT_DATA_FOLDER_ID)는 JSON 업무 기록이라 선적서류를 찾지 않는다."""
    s = get_settings()
    out = []
    ship = shipping_folder_id() if status()["ok"] else ""
    if ship:
        out.append(("shipping", SHIPPING_FOLDER_NAME, ship))
    if s.drive_inbox_folder_id:
        out.append(("inbox", "서류 접수", s.drive_inbox_folder_id))
    return out


def _children(folder_id: str, h: dict[str, str]) -> list[dict]:
    """폴더 안 항목 전부(페이지 넘김). [{id, name, mimeType, size}]"""
    out: list[dict] = []
    token = ""
    while True:
        params = {
            "q": f"'{folder_id}' in parents and trashed = false",
            "fields": "nextPageToken,files(id,name,mimeType,size)",
            "pageSize": "200",
            **ALL_DRIVES,
        }
        if token:
            params["pageToken"] = token
        r = httpx.get(API, params=params, headers=h, timeout=30)
        r.raise_for_status()
        body = r.json()
        out += body.get("files", [])
        token = body.get("nextPageToken", "")
        if not token:
            return out


def is_doc(f: dict) -> bool:
    return f.get("mimeType") == SHEET_MIME or str(f.get("name", "")).lower().endswith(DOC_EXTS)


def shipment_folders() -> tuple[list[dict], str]:
    """선적 건 후보: 서류 파일이 바로 들어 있는 폴더(폴더 1개 = 선적서류 1건, RULES 11-1).
    [{root, folder_id, path:[이름...], files:[{id, name, mimeType, size}]}], 이유(연결 안 되면)."""
    st = status()
    if not st["ok"]:
        return [], f"드라이브 미연결: {st['reason']}"
    h = google_auth.headers()
    if not h:
        return [], "드라이브 미연결: 구글 토큰 갱신 실패(token.json을 다시 만들어 주세요)"
    out: list[dict] = []
    opened = 0
    try:
        for key, _label, root_id in roots():
            queue: list[tuple[str, list[str]]] = [(root_id, [])]
            while queue and opened < MAX_FOLDERS:
                fid, path = queue.pop(0)
                opened += 1
                items = _children(fid, h)
                docs = [i for i in items if i.get("mimeType") != FOLDER_MIME and is_doc(i)]
                if docs and path:
                    out.append({"root": key, "folder_id": fid, "path": path, "files": docs})
                if len(path) >= MAX_DEPTH:
                    continue
                for i in items:
                    name = str(i.get("name", ""))
                    if i.get("mimeType") == FOLDER_MIME and not any(
                        w in name for w in SKIP_FOLDER_WORDS
                    ):
                        queue.append((i["id"], [*path, name]))
    except httpx.HTTPError as e:
        code = getattr(getattr(e, "response", None), "status_code", None)
        why = (
            "권한 없음(폴더 공유·로그인 계정 확인)" if code in (401, 403, 404) else type(e).__name__
        )
        return out, f"드라이브 읽기 실패({why})"
    return out, ""


def files_in(folder_id: str) -> list[dict]:
    """폴더 안 서류 파일(읽기만). 연결 안 되면 빈 목록."""
    h = google_auth.headers()
    if not h or not status()["ok"]:
        return []
    return [i for i in _children(folder_id, h) if i.get("mimeType") != FOLDER_MIME and is_doc(i)]


def download_doc(f: dict) -> tuple[str, bytes] | None:
    """(파일 이름, 바이트). 구글 시트는 엑셀로 내려받는다. 연결 안 되면 None."""
    h = google_auth.headers()
    if not h:
        return None
    if f.get("mimeType") == SHEET_MIME:
        r = httpx.get(
            f"{API}/{f['id']}/export",
            params={"mimeType": XLSX_MIME, "supportsAllDrives": "true"},
            headers=h,
            timeout=120,
        )
        r.raise_for_status()
        name = str(f.get("name", "sheet"))
        return (name if name.lower().endswith(".xlsx") else f"{name}.xlsx"), r.content
    return str(f.get("name", "file")), download(f["id"], h)
