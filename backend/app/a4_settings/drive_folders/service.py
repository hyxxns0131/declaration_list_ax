"""기업 설정 '드라이브 접수 폴더': 화주를 고르면 자기 가명 폴더를 자동으로 찾아 연결하고 안의 항목을 보여 준다.
담당: JUJ (A4-1, 팀 보안 기준·협의 11/30, 자동 표시 12/02). origin/JUJ(11d8037)의 연결 코드를 재사용.

- 드라이브는 조회만 한다(core/storage/drive.list_children, GET). 폴더 생성·이동·삭제·다운로드는 하지 않는다.
- 가명 규칙: 화주 별칭 + '기업'(A사 → A기업, C사 → C기업). 각 화주는 자기 가명 폴더에만 연결된다.
  접수 폴더(DRIVE_INBOX_FOLDER_ID) 바로 아래에서 이름이 정확히 같은 폴더가 하나면 연결, 없으면 not_found,
  여러 개면 ambiguous(임의로 고르지 않음). 수동 고르기·연결 버튼은 없다.
- 폴더 ID는 DATA_DIR/shipper_drive_folders.json(git 제외, store.py)에만 저장한다.
  폴더·파일 ID와 원래 폴더 이름은 API 응답·로그·오류 문구에 넣지 않는다.
- 연결된 폴더 안 항목: 화주 폴더 '안에서만' 깊이 MAX_DEPTH까지(실제 구조 12/02 확인: 화주 폴더 → 묶음 폴더 →
  건별 폴더 → 서류 파일 = 깊이 3), 여는 폴더 MAX_FOLDERS개·항목 MAX_ITEMS개까지. 같은 깊이 폴더는 동시에 몇 개씩 조회.
  이름(폴더명은 B/L 번호 등 코드 포함)은 core/masking으로 실제 화주명 부분만 가린 뒤 보낸다.
  화주명 목록(DATA_DIR/mask_names.json, core/mask_names가 Supabase 읽기로 생성)이 없으면 가릴 수 없으므로
  이름을 보내지 않고 종류만 보낸다(원문 표시 우회 없음).
- 자동 접수(drive.inbox_folders)는 이 연결을 쓰지 않는다(기존 접수 로직 유지). folder_id_for()는 서버 안에서만 쓴다.
"""

import json
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

import httpx

from app.a4_settings.drive_folders import store
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import registry
from app.core import masking
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive, google_auth

PSEUDONYM_SUFFIX = "기업"  # 임시 기준(팀 협의 11/30): 화주 별칭 + '기업' = 드라이브 화주 폴더 가명
MAX_DEPTH = 3  # 화주 폴더 기준 1=바로 아래 … 3=건별 폴더 안 서류(실제 구조 12/02)
MAX_FOLDERS = 80  # 한 번 표시할 때 여는 하위 폴더 수 상한(드라이브 조회 수 제한)
MAX_ITEMS = 300  # 표시 항목 상한
WORKERS = 6  # 같은 깊이 폴더를 동시에 조회하는 수

CONNECTED = "connected"
NOT_FOUND = "not_found"
AMBIGUOUS = "ambiguous"

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")  # shippers/service.py ID_RE와 같은 형식

# 항목 종류(이름 대신 보여 줄 수 있는 정보). mimeType 우선, 없으면 확장자
_KIND_BY_MIME = {
    drive.FOLDER_MIME: "folder",
    "application/pdf": "pdf",
    "application/vnd.google-apps.spreadsheet": "sheet",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": "excel",
    "application/vnd.ms-excel": "excel",
}
_KIND_BY_EXT = {
    ".pdf": "pdf",
    ".xlsx": "excel",
    ".xlsm": "excel",
    ".xls": "excel",
    ".csv": "excel",
    ".jpg": "image",
    ".jpeg": "image",
    ".png": "image",
}


def _seed(rules_dir: Path) -> dict:
    return json.loads((rules_dir / "customs_code.json").read_text(encoding="utf-8")).get("seed", {})


def _alias_of(shipper_id: str, reg: dict, seed: dict) -> str | None:
    """등록부(active) → 기본 화주 seed 순서로 별칭을 찾는다."""
    entry = reg.get(shipper_id)
    if entry and entry.get("status") == registry.ACTIVE and entry.get("alias"):
        return str(entry["alias"])
    if shipper_id in seed and seed[shipper_id].get("alias"):
        return str(seed[shipper_id]["alias"])
    return None


def own_label(shipper_id: str, rules_dir: Path = RULES_DIR) -> str:
    """이 화주의 폴더 가명(별칭 + '기업'). 화주가 없거나(삭제 포함) 별칭이 없으면 오류.
    화주 존재는 A4 shippers.exists()(저장소 기본 화주 + DATA_DIR 신규 화주, 삭제 제외)로 판단한다."""
    # shippers.service가 이 모듈을 불러오므로 함수 안에서 불러 순환을 피한다
    from app.a4_settings.shippers.service import exists

    if not _ID_RE.match(shipper_id) or not exists(shipper_id, rules_dir):
        raise AppError("not_found", "화주 설정이 없습니다.", 404)
    alias = _alias_of(shipper_id, registry.load()["shippers"], _seed(rules_dir))
    if not alias:
        raise AppError("no_alias", "이 화주의 별칭이 없어 드라이브 폴더를 찾을 수 없습니다.", 409)
    return f"{alias}{PSEUDONYM_SUFFIX}"


def _headers() -> dict[str, str]:
    h = google_auth.headers()  # 토큰 만료 시 google_auth의 정상 갱신 절차를 따른다
    if not h:
        raise AppError("google_login_required", "구글 로그인이 필요합니다.", 409)
    return h


def _list(folder_id: str, h: dict[str, str]) -> list[dict]:
    try:
        return drive.list_children(folder_id, h)
    except httpx.HTTPError as e:
        raise AppError(
            "google_error", f"드라이브 폴더 목록을 읽지 못했습니다({type(e).__name__}).", 502
        ) from None


def _inbox_folders(h: dict[str, str]) -> list[dict]:
    """접수 폴더 바로 아래 '폴더'만(id·name). 서버 안에서만 쓴다."""
    folder_id = get_settings().drive_inbox_folder_id
    if not folder_id:
        raise AppError("folder_not_configured", "드라이브 접수 폴더가 설정되지 않았습니다.", 409)
    return [c for c in _list(folder_id, h) if c.get("mimeType") == drive.FOLDER_MIME]


def _kind(item: dict) -> str:
    mime = str(item.get("mimeType", ""))
    if mime in _KIND_BY_MIME:
        return _KIND_BY_MIME[mime]
    name = str(item.get("name", "")).lower()
    for ext, kind in _KIND_BY_EXT.items():
        if name.endswith(ext):
            return kind
    if mime.startswith("image/"):
        return "image"
    return "other"


def _is_folder(item: dict) -> bool:
    return item.get("mimeType") == drive.FOLDER_MIME


def _order(children: list[dict]) -> list[dict]:
    """폴더 먼저, 그다음 이름순(정렬은 서버 안에서만 원래 이름으로 한다)."""
    return sorted(children, key=lambda c: (not _is_folder(c), str(c.get("name", ""))))


def walk(root_id: str, h: dict[str, str]) -> tuple[list[tuple[int, dict]], bool]:
    """화주 폴더(root_id) '안에서만' 깊이 MAX_DEPTH까지 조회해 (깊이, 항목)을 폴더→안의 항목 순서로 돌려준다.
    같은 깊이 폴더는 WORKERS개씩 동시에 조회하고, 여는 폴더는 MAX_FOLDERS개까지. 넘으면 truncated=True."""
    tree: dict[str, list[dict]] = {}
    level, depth, opened, truncated = [root_id], 1, 0, False
    with ThreadPoolExecutor(max_workers=WORKERS) as pool:
        while level and depth <= MAX_DEPTH:
            room = MAX_FOLDERS + 1 - opened  # +1: 화주 폴더 자신
            if len(level) > room:
                level, truncated = level[: max(room, 0)], True
            if not level:
                break
            opened += len(level)
            results = list(pool.map(lambda fid: _list(fid, h), level))
            nxt: list[str] = []
            for fid, children in zip(level, results, strict=True):
                ordered = _order(children)
                tree[fid] = ordered
                if depth < MAX_DEPTH:
                    nxt += [str(c["id"]) for c in ordered if _is_folder(c) and c.get("id")]
            level, depth = nxt, depth + 1

    out: list[tuple[int, dict]] = []

    def emit(fid: str, d: int) -> None:
        for c in tree.get(fid, []):
            out.append((d, c))
            if _is_folder(c) and c.get("id") in tree:
                emit(str(c["id"]), d + 1)

    emit(root_id, 1)
    if len(out) > MAX_ITEMS:
        out, truncated = out[:MAX_ITEMS], True
    return out, truncated


def items_view(entries: list[tuple[int, dict]], names: list[str]) -> list[dict]:
    """순수 함수: (깊이, 드라이브 항목) → 화면용 {name, kind, depth}. ID는 넣지 않는다.
    - names(가릴 화주명 목록)가 있으면: 폴더명(영문·숫자 코드, B/L 번호 포함)과 파일 이름을 모두 보내되
      core/masking 화면 마스킹으로 실제 화주명 부분만 [화주]로 바꾼다(가명 'A기업' → 'A사', 연락처도 가림).
    - names가 비면 실명을 가릴 수 없으므로 원문을 보내지 않는다: name=None(종류만).
      목록은 core/mask_names가 Supabase(읽기)에서 만든다(서버 시작 시 자동)."""
    out = []
    for depth, c in entries:
        raw = str(c.get("name", ""))
        name = masking.mask_screen_text(raw, names) if names and raw else None
        out.append({"name": name, "kind": _kind(c), "depth": depth})
    return out


def _remember(shipper_id: str, own: str, folder_id: str, rules_dir: Path) -> None:
    """자동으로 찾은 폴더 ID를 저장(바뀌었을 때만). 잠금 안에서 화주·가명을 다시 확인한다."""
    if folder_id_for(shipper_id, rules_dir) == folder_id:
        return
    try:
        with registry.locked():
            # 드라이브 조회 사이에 화주가 삭제·변경됐을 수 있다(delete_shipper도 같은 잠금을 쓴다)
            if own_label(shipper_id, rules_dir) != own:
                raise AppError("not_found", "화주 설정이 없습니다.", 404)
            data = store.load()
            data["folders"][shipper_id] = {
                "folder_id": folder_id,
                "label": own,
                "saved_at": datetime.now().isoformat(timespec="seconds"),
            }
            store.save(data)
    except registry.LockTimeout:
        raise AppError(
            "busy", "다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None


def auto_folder(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """화주를 고르면 부르는 함수: 자기 가명 폴더 자동 연결 + 안의 항목(가린 이름·종류).
    응답: {status, label, items, truncated, names_hidden}. status = connected | not_found | ambiguous.
    로그인 없음·접수 폴더 미설정·드라이브 오류는 AppError(409·409·502)."""
    own = own_label(shipper_id, rules_dir)
    h = _headers()
    matches = [c for c in _inbox_folders(h) if c.get("name") == own and c.get("id")]
    base = {"label": own, "items": [], "truncated": False, "names_hidden": False}
    if not matches:
        return {**base, "status": NOT_FOUND}
    if len(matches) > 1:
        return {**base, "status": AMBIGUOUS}
    folder_id = str(matches[0]["id"])
    _remember(shipper_id, own, folder_id, rules_dir)
    entries, truncated = walk(folder_id, h)
    names = masking.screen_names()
    return {
        **base,
        "status": CONNECTED,
        "items": items_view(entries, names),
        "truncated": truncated,
        "names_hidden": not names,
    }


def folder_id_for(shipper_id: str, rules_dir: Path = RULES_DIR) -> str | None:
    """서버 안에서만 쓰는 공개 함수: 연결된 폴더 ID. API 응답으로 내보내지 않는다.
    화주가 없거나(삭제됨) 저장된 가명이 지금 자기 가명과 다르면 None."""
    try:
        own = own_label(shipper_id, rules_dir)
    except AppError:
        return None
    entry = store.load()["folders"].get(shipper_id)
    if not entry or entry.get("label") != own or not entry.get("folder_id"):
        return None
    return str(entry["folder_id"])


def forget_locked(shipper_id: str) -> None:
    """화주 삭제 시 연결 항목을 지운다. 호출하는 쪽이 registry.locked() 안에서 부른다(잠금은 다시 걸 수 없음)."""
    data = store.load()
    if data["folders"].pop(shipper_id, None) is not None:
        store.save(data)
