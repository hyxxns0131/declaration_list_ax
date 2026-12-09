"""기업 설정 '드라이브 접수 폴더': 화주를 고르면 자기 가명 폴더를 자동으로 찾아 연결하고 안의 항목을 보여 준다.
담당: JUJ (A4-1, 팀 보안 기준·협의 11/30, 자동 표시 12/02). origin/JUJ(11d8037)의 연결 코드를 재사용.

- 드라이브는 조회만 한다(core/storage/drive.list_children, GET). 폴더 생성·이동·삭제·다운로드는 하지 않는다.
- 폴더 이름 검색(12/08): 내부 가명(별칭, 사용자가 입력한 화주명이 아님) 기준으로 'A사' → 없으면 'A기업' → 없으면 'A'
  순서로 찾는다(B사·신규 화주 C사·D사도 같음). 접수 폴더(DRIVE_INBOX_FOLDER_ID) 바로 아래에서 이름이 정확히 같은
  폴더가 하나면 연결, 앞 순위 이름이 여러 개면 ambiguous(임의로 고르지 않고 뒤 순위로 넘어가지 않음), 모두 없으면 not_found.
  이미 저장된 연결(12/09 보완): 같은 ID의 폴더가 지금 접수 폴더 아래에 허용된 이름(위 후보 중 하나)으로 있으면
  그대로 쓴다. 이름이 A기업 → A사처럼 허용된 이름으로 바뀌었으면 같은 ID를 유지하고 저장된 이름만 고친다.
  연결이 유효하면 A사 폴더가 새로 생겨도 옮겨 가지 않는다. 저장된 폴더가 목록에 없으면 그 폴더만 드라이브에 다시
  물어 확인하고(목록 상한 때문에 빠졌을 수도 있음), 지워짐(404)·휴지통·접수 폴더 밖으로 옮겨짐·허용되지 않는 이름일
  때만 '유효하지 않음'으로 보고 다시 찾는다. 다시 찾아 하나면 새 폴더로 바꾸고, 없거나 여러 개면 예전 연결을 지우고
  그 상태를 안내한다(임의로 고르지 않음). 통신 오류·로그인 만료·권한 오류(403)는 확인하지 못한 것이므로 저장된
  연결을 지우거나 바꾸지 않고 오류로 돌려준다. 이 확인은 화면의 최초 조회·[다시 불러오기] 때만 한다. 수동 고르기·연결 버튼은 없다.
- 폴더 ID는 DATA_DIR/shipper_drive_folders.json(git 제외, store.py)에만 저장한다.
  폴더·파일 ID와 원래 폴더 이름은 API 응답·로그·오류 문구에 넣지 않는다.
- 연결된 폴더 안 항목: 화주 폴더 '안에서만' 깊이 MAX_DEPTH까지(실제 구조 12/02 확인: 화주 폴더 → 묶음 폴더 →
  건별 폴더 → 서류 파일 = 깊이 3), 여는 폴더 MAX_FOLDERS개·항목 MAX_ITEMS개까지. 같은 깊이 폴더는 동시에 몇 개씩 조회.
  이름(폴더명은 B/L 번호 등 코드 포함)은 core/masking으로 실제 화주명 부분만 가린 뒤 보낸다.
- 목록 분류(12/08, 화주설정 목록 표시에만): 화주 폴더 '바로 아래' 폴더 이름으로 나누고 그 하위 항목도 같은 분류를 따른다.
  '현품사진 및 한글표시 사항' → 제품 자료(product_items), '결과물' → 목록에서 제외(열지도 않음),
  '처리완료' → 접수 건 목록에 조회용으로 표시하되 done=True(12/09, 재처리 대상 아님, 새 접수 건 뒤에 둠),
  그 밖의 폴더·파일(선적 건 폴더 이름은 숫자·B/L 번호·날짜 등 무엇이든) → 접수 건(items). 이름 비교는 띄어쓰기 무시.
  다른 팀원의 자료 찾기·접수 처리(drive.inbox_folders, a2·a3)는 이 분류를 쓰지 않는다.
  화주명 목록(DATA_DIR/mask_names.json, core/mask_names가 Supabase 읽기로 생성)이 없으면 가릴 수 없으므로
  이름을 보내지 않고 종류만 보낸다(원문 표시 우회 없음).
- 자동 접수(drive.inbox_folders)는 이 연결을 쓰지 않는다(기존 접수 로직 유지). folder_id_for()는 서버 안에서만 쓴다.
- [폴더 열기](12/09): open_url()이 이 화주에 저장된 연결 폴더가 아직 그 이름으로 있는지 드라이브에서 확인한 뒤
  드라이브 열기 주소(https://drive.google.com/drive/folders/<ID>)를 준다. 주소 자체에는 폴더 ID가 들어 있으므로
  이 응답만 예외이고, 주소는 화면이 새 탭 링크로만 쓴다(목록·안내·오류 문구·로그에는 ID를 넣지 않음).
  상위 공용 폴더(접수 폴더)는 열지 않는다. 업로드·폴더 만들기·옮기기는 하지 않는다(사용자가 열린 드라이브에서 직접).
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

# 드라이브 화주 폴더 이름 검색 순서(12/08): 별칭 + '사' → '기업'(팀 협의 11/30의 예전 기준) → 별칭만
FOLDER_SUFFIXES = ("사", "기업", "")
MAX_DEPTH = 3  # 화주 폴더 기준 1=바로 아래 … 3=건별 폴더 안 서류(실제 구조 12/02)
MAX_FOLDERS = 80  # 한 번 표시할 때 여는 하위 폴더 수 상한(드라이브 조회 수 제한)
MAX_ITEMS = 300  # 표시 항목 상한
WORKERS = 6  # 같은 깊이 폴더를 동시에 조회하는 수

# 화주 폴더 바로 아래 폴더 분류(12/08). 이름의 띄어쓰기는 무시하고 같으면 해당
PRODUCT_FOLDERS = ("현품사진 및 한글표시 사항",)
EXCLUDED_FOLDERS = ("결과물",)
DONE_FOLDERS = ("처리완료",)  # 12/09: 제외하지 않고 접수 건에 '처리완료'로 표시(조회용)
INTAKE = "intake"
DONE = "done"
PRODUCT = "product"
EXCLUDED = "excluded"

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


def folder_labels(shipper_id: str, rules_dir: Path = RULES_DIR) -> list[str]:
    """이 화주의 폴더 이름 후보, 찾는 순서대로(A사 → A기업 → A). 화주가 없거나(삭제 포함) 별칭이 없으면 오류.
    화주 존재는 A4 shippers.exists()(저장소 기본 화주 + DATA_DIR 신규 화주, 삭제 제외)로 판단한다."""
    # shippers.service가 이 모듈을 불러오므로 함수 안에서 불러 순환을 피한다
    from app.a4_settings.shippers.service import exists

    if not _ID_RE.match(shipper_id) or not exists(shipper_id, rules_dir):
        raise AppError("not_found", "화주 설정이 없습니다.", 404)
    alias = _alias_of(shipper_id, registry.load()["shippers"], _seed(rules_dir))
    if not alias:
        raise AppError("no_alias", "이 화주의 별칭이 없어 드라이브 폴더를 찾을 수 없습니다.", 409)
    return [f"{alias}{suffix}" for suffix in FOLDER_SUFFIXES]


def _headers() -> dict[str, str]:
    h = google_auth.headers()  # 토큰 만료 시 google_auth의 정상 갱신 절차를 따른다
    if not h:
        raise AppError("google_login_required", "구글 로그인이 필요합니다.", 409)
    return h


def _list(folder_id: str, h: dict[str, str]) -> list[dict]:
    """폴더 목록. 드라이브 응답 상태로만 오류를 나눈다(12/09): 401 로그인 필요 · 403 권한 없음 · 그 밖 통신·드라이브 오류."""
    try:
        return drive.list_children(folder_id, h)
    except httpx.HTTPStatusError as e:
        if e.response.status_code == 401:
            raise AppError("google_login_required", "구글 로그인이 필요합니다.", 409) from None
        if e.response.status_code == 403:
            raise AppError(
                "drive_permission_denied", "드라이브 폴더를 읽을 권한이 없습니다.", 409
            ) from None
        raise AppError(
            "google_error",
            f"드라이브 폴더 목록을 읽지 못했습니다(HTTP {e.response.status_code}).",
            502,
        ) from None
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


def _squash(name: str) -> str:
    return re.sub(r"\s+", "", name)


_PRODUCT_KEYS = {_squash(n) for n in PRODUCT_FOLDERS}
_EXCLUDED_KEYS = {_squash(n) for n in EXCLUDED_FOLDERS}
_DONE_KEYS = {_squash(n) for n in DONE_FOLDERS}
# 화주 폴더 바로 아래에서 여는 순서: 제품 자료 → 새 접수 건 → 처리완료(조회 수 제한에 새 접수 건이 밀리지 않게)
_OPEN_ORDER = {PRODUCT: 0, INTAKE: 1, DONE: 2}


def top_area(item: dict) -> str:
    """화주 폴더 바로 아래 항목의 분류: 제품 자료·처리완료·제외·그 밖(접수 건). 파일은 늘 접수 건."""
    if not _is_folder(item):
        return INTAKE
    key = _squash(str(item.get("name", "")))
    if key in _EXCLUDED_KEYS:
        return EXCLUDED
    if key in _PRODUCT_KEYS:
        return PRODUCT
    if key in _DONE_KEYS:
        return DONE
    return INTAKE


def walk(root_id: str, h: dict[str, str]) -> tuple[list[tuple[int, dict, str]], bool, list[str]]:
    """화주 폴더(root_id) '안에서만' 깊이 MAX_DEPTH까지 조회해 (깊이, 항목, 분류)를 폴더→안의 항목 순서로 돌려준다.
    분류는 화주 폴더 바로 아래 조상 폴더의 top_area. 제외 폴더(결과물)는 열지 않고 목록에도 넣지 않는다.
    제품 자료 → 새 접수 건 → 처리완료 순서로 열어(조회 수 제한에 밀리지 않게) 같은 깊이 폴더는 WORKERS개씩 동시에 조회하고,
    여는 폴더는 MAX_FOLDERS개까지, 항목은 MAX_ITEMS개까지(제외 항목은 세지 않음). 넘으면 truncated=True.
    세 번째 값: 제외한 폴더의 기준 이름(중복 없이)."""
    tree: dict[str, list[dict]] = {}
    excluded: list[str] = []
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
                if depth == 1:  # 화주 폴더 바로 아래: 제외 폴더는 빼고, 제품 자료 폴더를 먼저
                    for c in ordered:
                        if top_area(c) == EXCLUDED:
                            excluded.append(_squash(str(c.get("name", ""))))
                    ordered = [c for c in ordered if top_area(c) != EXCLUDED]
                    ordered.sort(key=lambda c: _OPEN_ORDER[top_area(c)])
                tree[fid] = ordered
                if depth < MAX_DEPTH:
                    nxt += [str(c["id"]) for c in ordered if _is_folder(c) and c.get("id")]
            level, depth = nxt, depth + 1

    out: list[tuple[int, dict, str]] = []

    def emit(fid: str, d: int, area: str | None) -> None:
        for c in tree.get(fid, []):
            a = area or top_area(c)
            out.append((d, c, a))
            if _is_folder(c) and c.get("id") in tree:
                emit(str(c["id"]), d + 1, a)

    emit(root_id, 1, None)
    if len(out) > MAX_ITEMS:
        out, truncated = out[:MAX_ITEMS], True
    return out, truncated, sorted(set(excluded), key=EXCLUDED_FOLDERS.index)


def items_view(entries: list[tuple[int, dict]], names: list[str], done: bool = False) -> list[dict]:
    """순수 함수: (깊이, 드라이브 항목) → 화면용 {name, kind, depth, done}. ID는 넣지 않는다.
    - done: 처리완료 폴더와 그 안 항목(조회용 표시, 재처리 대상 아님).
    - names(가릴 화주명 목록)가 있으면: 폴더명(영문·숫자 코드, B/L 번호 포함)과 파일 이름을 모두 보내되
      core/masking 화면 마스킹으로 실제 화주명 부분만 [화주]로 바꾼다(가명 'A기업' → 'A사', 연락처도 가림).
    - names가 비면 실명을 가릴 수 없으므로 원문을 보내지 않는다: name=None(종류만).
      목록은 core/mask_names가 Supabase(읽기)에서 만든다(서버 시작 시 자동)."""
    out = []
    for depth, c in entries:
        raw = str(c.get("name", ""))
        name = masking.mask_screen_text(raw, names) if names and raw else None
        out.append({"name": name, "kind": _kind(c), "depth": depth, "done": done})
    return out


def _remember(shipper_id: str, own: str, folder_id: str, rules_dir: Path) -> None:
    """자동으로 찾은 폴더 ID·이름을 저장(ID나 이름이 바뀌었을 때만). 잠금 안에서 화주·가명을 다시 확인한다."""
    entry = store.load()["folders"].get(shipper_id) or {}
    if folder_id_for(shipper_id, rules_dir) == folder_id and entry.get("label") == own:
        return
    try:
        with registry.locked():
            # 드라이브 조회 사이에 화주가 삭제·변경됐을 수 있다(delete_shipper도 같은 잠금을 쓴다)
            if own not in folder_labels(shipper_id, rules_dir):
                raise AppError("not_found", "화주 설정이 없습니다.", 404)
            data = store.load()
            old = data["folders"].get(shipper_id) or {}
            data["folders"][shipper_id] = {
                "folder_id": folder_id,
                "label": own,
                "saved_at": datetime.now().isoformat(timespec="seconds"),
            }
            # 같은 폴더(이름만 바뀜)면 기본 폴더 준비 기록을 이어받고, 다른 폴더로 바뀌면 다시 준비한다
            if old.get("folder_id") == folder_id and old.get(BASE_KEY):
                data["folders"][shipper_id][BASE_KEY] = old[BASE_KEY]
            store.save(data)
    except registry.LockTimeout:
        raise AppError(
            "busy", "다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None


FOLDER_URL = "https://drive.google.com/drive/folders/{}"
_NOT_LINKED = (
    "이 화주의 드라이브 폴더가 아직 연결되지 않았습니다. [다시 불러오기]로 먼저 연결해 주세요."
)
_UNAVAILABLE = "연결된 폴더를 열 수 없습니다(지워졌거나 이름이 바뀌었거나 권한이 없음). [다시 불러오기]로 다시 연결해 주세요."


def _meta_raw(folder_id: str, h: dict[str, str]) -> tuple[int, dict | None]:
    """폴더 한 개 정보(이름·종류·휴지통·상위 폴더)를 읽는다 → (HTTP 상태, 본문|None). 통신 오류·5xx 등은 google_error.
    403·404는 호출하는 쪽이 뜻을 정한다(열기: 열 수 없음 / 연결 확인: 404만 '지워짐', 403은 확인 못 함)."""
    try:
        r = drive.google_request(
            "GET",
            f"{drive.API}/{folder_id}",
            headers=h,
            params={"fields": "id,name,mimeType,trashed,parents", "supportsAllDrives": "true"},
            timeout=30,
        )
    except httpx.HTTPError as e:
        raise AppError(
            "google_error", f"드라이브 폴더를 확인하지 못했습니다({type(e).__name__}).", 502
        ) from None
    if r.status_code in (403, 404):
        return r.status_code, None
    if r.status_code >= 400:
        raise AppError(
            "google_error", f"드라이브 폴더를 확인하지 못했습니다(HTTP {r.status_code}).", 502
        )
    return r.status_code, r.json()


def _folder_meta(folder_id: str, h: dict[str, str]) -> dict | None:
    """[폴더 열기]용: 없거나 권한이 없으면 None."""
    return _meta_raw(folder_id, h)[1]


def _usable(meta: dict | None, labels: list[str], inbox_id: str) -> bool:
    """지금 접수 폴더 바로 아래에 있는, 휴지통에 없는, 허용된 이름(A사·A기업·A)의 폴더인지."""
    return bool(
        meta
        and not meta.get("trashed")
        and meta.get("mimeType") == drive.FOLDER_MIME
        and meta.get("name") in labels
        and inbox_id in (meta.get("parents") or [])
    )


def open_url(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """[폴더 열기]: 이 화주에 연결된 드라이브 폴더의 열기 주소 {label, url}.
    화주 없음 404, 구글 로그인 없음 409, 연결 없음 folder_not_linked 409, 폴더가 없어졌거나 이름이 바뀜·권한 없음
    folder_unavailable 409, 드라이브 오류 502. 드라이브는 읽기만 한다."""
    folder_labels(shipper_id, rules_dir)  # 없는(삭제된) 화주면 404
    h = _headers()
    folder_id = folder_id_for(shipper_id, rules_dir)
    if (
        not folder_id or folder_id == get_settings().drive_inbox_folder_id
    ):  # 상위 공용 폴더는 열지 않음
        raise AppError("folder_not_linked", _NOT_LINKED, 409)
    meta = _folder_meta(folder_id, h)
    # 같은 ID가 지금 접수 폴더 아래에 허용된 이름으로 있을 때만(밖으로 옮겨졌거나 지워졌으면 열지 않음)
    if not _usable(
        meta, folder_labels(shipper_id, rules_dir), get_settings().drive_inbox_folder_id
    ):
        raise AppError("folder_unavailable", _UNAVAILABLE, 409)
    return {"label": str(meta["name"]), "url": FOLDER_URL.format(folder_id)}


_EMPTY = {
    "items": [],
    "product_items": [],
    "excluded": [],
    "truncated": False,
    "names_hidden": False,
}


def auto_folder(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """화주를 고르면 부르는 함수: 자기 가명 폴더 자동 연결 + 안의 항목(가린 이름·종류).
    응답: {status, label, items, truncated, names_hidden}. status = connected | not_found | ambiguous.
    로그인 없음·접수 폴더 미설정·드라이브 오류는 AppError(409·409·502)."""
    h = _headers()
    found = resolve(shipper_id, h, rules_dir)
    if found[0] != CONNECTED:
        return {"label": found[1], **_EMPTY, "status": found[0]}
    _, own, folder_id = found
    base = {"label": own, **_EMPTY}
    # 신규 화주 기본 폴더(12/09): 처음 연결됐거나 다른 폴더로 바뀐 뒤 한 번, 실패했으면 BASE_RETRY_SECONDS 뒤 다시.
    # 이미 준비됐으면 드라이브를 더 부르지 않는다(목록을 열 때마다 만들지 않음). 목록보다 먼저 해서 새 폴더도 보이게
    base_folders = (
        prepare_base_folders(shipper_id, rules_dir)
        if _base_due(shipper_id, folder_id, rules_dir)
        else base_status(shipper_id, rules_dir)
    )
    entries, truncated, excluded = walk(folder_id, h)
    names = masking.screen_names()
    return {
        **base,
        "status": CONNECTED,
        # 접수 건(선적 건 폴더·서류)과 제품 자료(현품사진 및 한글표시 사항)를 나눠 보낸다. 같은 항목은 한쪽에만
        # 처리완료는 접수 건 목록 끝에 done=True로(새 접수 건과 구분, 조회용)
        "items": items_view([(d, c) for d, c, a in entries if a == INTAKE], names)
        + items_view([(d, c) for d, c, a in entries if a == DONE], names, done=True),
        "product_items": items_view([(d, c) for d, c, a in entries if a == PRODUCT], names),
        "excluded": excluded,
        "truncated": truncated,
        "names_hidden": not names,
        "base_folders": base_folders,
    }


# ── 신규 화주 기본 폴더(12/09, 사용자 승인): 화주 폴더 바로 아래 '현품사진 및 한글표시 사항'·'결과물'·'처리완료' ──
# A사·B사 드라이브와 같은 구조. 이름은 정확히(접두어 없이): 자료 검색·목록 분류·결과물 시트가 이 이름으로 찾는다.
# 띄어쓰기만 다른 기존 폴더('처리 완료' — B사 실제 폴더)는 같은 폴더로 보고 새로 만들지 않는다(목록 분류와 같은 기준).
BASE_FOLDERS = (PRODUCT_FOLDERS[0], EXCLUDED_FOLDERS[0], DONE_FOLDERS[0])
BASE_KEY = "base_folders"  # store 항목 안 준비 기록 {state, folder_id, at, reason}
BASE_READY = "ready"
BASE_FAILED = "failed"
BASE_NOT_APPLICABLE = "not_applicable"  # 기본 화주(A사·B사): 만들지 않음
BASE_RETRY_SECONDS = 600  # 실패 뒤 자동 재시도 간격([다시 불러오기] 때만. 버튼으로는 바로)


def _is_base_shipper(shipper_id: str, rules_dir: Path) -> bool:
    return shipper_id in _seed(rules_dir)


def _base_record(shipper_id: str) -> dict:
    return (store.load()["folders"].get(shipper_id) or {}).get(BASE_KEY) or {}


def base_status(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """저장된 준비 기록만(드라이브 안 부름) → {state, created, reason}. 지금 연결 폴더 기록이 아니면 state=None."""
    if _is_base_shipper(shipper_id, rules_dir):
        return {"state": BASE_NOT_APPLICABLE, "created": [], "reason": ""}
    rec = _base_record(shipper_id)
    if not rec or rec.get("folder_id") != folder_id_for(shipper_id, rules_dir):
        return {"state": None, "created": [], "reason": ""}
    return {"state": rec.get("state"), "created": [], "reason": rec.get("reason", "")}


def _base_due(shipper_id: str, folder_id: str, rules_dir: Path) -> bool:
    if _is_base_shipper(shipper_id, rules_dir):
        return False
    rec = _base_record(shipper_id)
    if rec.get("folder_id") != folder_id or not rec.get("state"):
        return True
    if rec["state"] == BASE_READY:
        return False
    try:
        waited = (datetime.now() - datetime.fromisoformat(str(rec.get("at")))).total_seconds()
    except ValueError:
        return True
    return waited >= BASE_RETRY_SECONDS


def _save_base(shipper_id: str, folder_id: str, state: str, reason: str) -> None:
    """준비 기록 저장(연결 폴더가 그사이 바뀌지 않았을 때만)."""
    try:
        with registry.locked():
            data = store.load()
            entry = data["folders"].get(shipper_id)
            if entry and str(entry.get("folder_id")) == folder_id:
                entry[BASE_KEY] = {
                    "state": state,
                    "folder_id": folder_id,
                    "at": datetime.now().isoformat(timespec="seconds"),
                    "reason": reason,
                }
                store.save(data)
    except registry.LockTimeout:
        pass  # 기록을 못 남기면 다음에 다시 확인(만들기는 있는 폴더를 다시 쓰므로 중복 없음)


def _create_folder(name: str, parent: str, h: dict[str, str]) -> None:
    """폴더 1개 만들기(core 드라이브 공용 요청 함수). 401·403·그 밖 오류를 AppError 코드로 나눈다."""
    try:
        r = drive.google_request(
            "POST",
            drive.API,
            params={"fields": "id", "supportsAllDrives": "true"},
            json={"name": name, "mimeType": drive.FOLDER_MIME, "parents": [parent]},
            headers=h,
            timeout=30,
        )
    except httpx.HTTPError as e:
        raise AppError(
            "google_error", f"드라이브 폴더를 만들지 못했습니다({type(e).__name__}).", 502
        ) from None
    if r.status_code == 401:
        raise AppError("google_login_required", "구글 로그인이 필요합니다.", 409)
    if r.status_code == 403:
        raise AppError("drive_permission_denied", "드라이브에 폴더를 만들 권한이 없습니다.", 409)
    if r.status_code >= 400:
        raise AppError(
            "google_error", f"드라이브 폴더를 만들지 못했습니다(HTTP {r.status_code}).", 502
        )


def _missing_base(kids: list[dict]) -> list[str]:
    have = {_squash(str(c.get("name", ""))) for c in kids if _is_folder(c)}
    return [n for n in BASE_FOLDERS if _squash(n) not in have]


def prepare_base_folders(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """신규 화주의 연결 폴더 바로 아래에 없는 기본 폴더만 만든다 → {state, created, reason}.
    - 기본 화주(A사·B사)는 만들지 않음(not_applicable). 연결이 없으면 failed(folder_not_linked).
    - 쓰기용 연습 드라이브(DRIVE_WRITE_FOLDER_ID)가 접수 폴더와 같을 때만 만든다(읽기 전용 드라이브 보호, core 11/30 기준).
    - 있는 폴더(띄어쓰기 무시)는 그대로 쓰고, 만든 뒤 목록을 다시 읽어 세 폴더가 모두 있을 때만 ready.
      로그인·권한·통신 오류는 failed + 이유 코드(준비됨으로 표시하지 않음). 지우기·옮기기·이름 바꾸기는 하지 않는다."""
    if _is_base_shipper(shipper_id, rules_dir):
        return {"state": BASE_NOT_APPLICABLE, "created": [], "reason": ""}
    folder_id = folder_id_for(shipper_id, rules_dir)
    if not folder_id:
        return {"state": BASE_FAILED, "created": [], "reason": "folder_not_linked"}
    s = get_settings()
    if not s.drive_write_folder_id or s.drive_inbox_folder_id != s.drive_write_folder_id:
        _save_base(shipper_id, folder_id, BASE_FAILED, "read_only_drive")
        return {"state": BASE_FAILED, "created": [], "reason": "read_only_drive"}
    created: list[str] = []
    try:
        h = _headers()
        for name in _missing_base(_list(folder_id, h)):
            _create_folder(name, folder_id, h)
            created.append(name)
        left = _missing_base(_list(folder_id, h))  # 만든 뒤 실제로 있는지 다시 확인
    except AppError as e:
        _save_base(shipper_id, folder_id, BASE_FAILED, e.code)
        return {"state": BASE_FAILED, "created": created, "reason": e.code}
    if left:
        _save_base(shipper_id, folder_id, BASE_FAILED, "not_confirmed")
        return {"state": BASE_FAILED, "created": created, "reason": "not_confirmed"}
    _save_base(shipper_id, folder_id, BASE_READY, "")
    return {"state": BASE_READY, "created": created, "reason": ""}


# ── 결과물 저장·처리완료 이동 위치(12/09, 사용자 승인): 연결된 화주 폴더 안의 기본 폴더 ──
def write_target(
    shipper_id: str, h: dict[str, str], rules_dir: Path = RULES_DIR
) -> tuple[str, str]:
    """서버 안에서만: 쓰기(결과물 저장·처리완료 이동)에 쓸 화주 폴더 → (폴더 ID, 이름).
    [다시 불러오기]·[검색 확인]과 같은 resolve(저장된 연결 우선, 없으면 A사 → A기업 → A)로 정한다.
    - 접수 폴더가 쓰기용 연습 드라이브(DRIVE_WRITE_FOLDER_ID)와 같을 때만(읽기 전용 드라이브 보호): 아니면 read_only_drive.
    - 화주 폴더 없음 shipper_folder_missing · 이름 겹침 shipper_folder_ambiguous(고르지 않음) — 다른 곳에 만들지 않는다.
    - 로그인·권한·통신 오류는 resolve의 AppError 그대로."""
    s = get_settings()
    if not s.drive_write_folder_id or s.drive_inbox_folder_id != s.drive_write_folder_id:
        raise AppError(
            "read_only_drive",
            "접수 폴더가 쓰기용 연습 드라이브가 아니어서 화주 폴더에 쓰지 않습니다.",
            409,
        )
    found = resolve(shipper_id, h, rules_dir)
    if found[0] == NOT_FOUND:
        raise AppError(
            "shipper_folder_missing", f"접수 폴더 아래에 화주 폴더({found[1]})가 없습니다.", 409
        )
    if found[0] == AMBIGUOUS:
        raise AppError(
            "shipper_folder_ambiguous",
            f"'{found[1]}' 이름의 화주 폴더가 여러 개라 고르지 않았습니다.",
            409,
        )
    return str(found[2]), str(found[1])  # type: ignore[misc]


def base_child(shipper_id: str, name: str, h: dict[str, str], rules_dir: Path = RULES_DIR) -> str:
    """서버 안에서만: 연결된 화주 폴더 바로 아래 기본 폴더(결과물·처리완료·현품사진 및 한글표시 사항) ID.
    띄어쓰기만 다른 기존 폴더('처리 완료')를 그대로 쓰고, 없으면 정확한 이름으로 하나 만든다(write_target 조건 안에서만).
    같은 이름이 여러 개면 base_folder_ambiguous(고르지 않음). A사·B사도 기존 폴더를 찾아 쓰기만 한다(있으면 만들지 않음)."""
    if name not in BASE_FOLDERS:
        raise ValueError(name)
    folder_id, label = write_target(shipper_id, h, rules_dir)
    hits = [
        c
        for c in _list(folder_id, h)
        if _is_folder(c) and _squash(str(c.get("name", ""))) == _squash(name)
    ]
    if len(hits) > 1:
        raise AppError(
            "base_folder_ambiguous",
            f"'{label}' 안에 '{name}' 폴더가 여러 개라 고르지 않았습니다.",
            409,
        )
    if hits:
        return str(hits[0]["id"])
    _create_folder(name, folder_id, h)
    made = [
        c
        for c in _list(folder_id, h)
        if _is_folder(c) and _squash(str(c.get("name", ""))) == _squash(name)
    ]
    if len(made) != 1:  # 만든 뒤 다시 읽어 하나만 있는지 확인(동시에 만들어졌으면 고르지 않음)
        raise AppError(
            "base_folder_ambiguous", f"'{label}' 안 '{name}' 폴더를 확인하지 못했습니다.", 409
        )
    return str(made[0]["id"])


def resolve(
    shipper_id: str, h: dict[str, str], rules_dir: Path = RULES_DIR
) -> tuple[str, str] | tuple[str, str, str]:
    """이 화주의 드라이브 화주 폴더 정하기(서버 안에서만 쓰는 공개 함수, 12/09 — [다시 불러오기]·[검색 확인] 공용).
    → (connected, 이름, 폴더 ID) | (not_found, 'A사·A기업·A') | (ambiguous, 이름).
    저장된 연결이 유효하면 그대로(A사 폴더가 새로 생겨도 옮겨 가지 않음), 없거나 유효하지 않으면 A사 → A기업 → A로
    다시 찾는다(여러 개면 고르지 않음). 찾으면 연결을 저장하고, 유효하지 않은 연결은 새 후보가 하나가 아닐 때 지운다.
    로그인 없음·접수 폴더 미설정 409, 권한 없음 folder_check_denied 409, 드라이브 오류 502(AppError)."""
    labels = folder_labels(shipper_id, rules_dir)
    inbox = [c for c in _inbox_folders(h) if c.get("id")]
    kept, stale = _kept(shipper_id, labels, inbox, h)
    found = kept or _search(labels, inbox)
    if found[0] != CONNECTED:
        if (
            stale
        ):  # 저장된 폴더가 유효하지 않음을 확인했고 새 후보도 하나가 아님 → 예전 연결을 지우고 안내
            _drop(shipper_id, stale)
        return found
    _remember(shipper_id, found[1], found[2], rules_dir)  # type: ignore[misc]
    return found


def _kept(
    shipper_id: str, labels: list[str], inbox: list[dict], h: dict[str, str]
) -> tuple[tuple[str, str, str] | None, str | None]:
    """저장된 연결 확인 → (유지할 연결|None, 유효하지 않다고 확인된 저장 ID|None).
    같은 ID가 접수 폴더 아래에 허용된 이름으로 있으면 유지(이름이 바뀌었으면 지금 이름으로).
    목록에 없으면 그 폴더만 다시 물어 본다: 404·휴지통·접수 폴더 밖·허용되지 않는 이름 → 유효하지 않음.
    403(권한)·통신 오류는 확인하지 못한 것이므로 저장값을 건드리지 않고 오류로 끝낸다."""
    entry = store.load()["folders"].get(shipper_id)
    if not entry or not entry.get("folder_id"):
        return None, None
    fid = str(entry["folder_id"])
    inbox_id = get_settings().drive_inbox_folder_id
    if fid == inbox_id:  # 상위 공용 폴더가 저장돼 있으면 유효하지 않음
        return None, fid
    listed = next((c for c in inbox if str(c["id"]) == fid), None)
    if listed is not None:
        name = listed.get("name")
        return ((CONNECTED, str(name), fid), None) if name in labels else (None, fid)
    status, meta = _meta_raw(fid, h)
    if status == 403:
        raise AppError(
            "folder_check_denied",
            "연결된 드라이브 폴더를 확인할 권한이 없습니다. 기존 연결은 그대로 두었습니다.",
            409,
        )
    if _usable(meta, labels, inbox_id):  # 목록 상한 등으로 빠졌을 뿐 그대로 있음
        return (CONNECTED, str(meta["name"]), fid), None  # type: ignore[index]
    return None, fid


def _drop(shipper_id: str, stale_id: str) -> None:
    """유효하지 않다고 확인된 연결만 지운다(그사이 다른 폴더로 바뀌었으면 두기)."""
    try:
        with registry.locked():
            data = store.load()
            entry = data["folders"].get(shipper_id)
            if entry and str(entry.get("folder_id")) == stale_id:
                del data["folders"][shipper_id]
                store.save(data)
    except registry.LockTimeout:
        raise AppError(
            "busy", "다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None


def _search(labels: list[str], inbox: list[dict]) -> tuple[str, str] | tuple[str, str, str]:
    """새로 찾기: 후보 순서대로 첫 이름에서 하나면 연결, 여러 개면 ambiguous(뒤 순위로 넘어가지 않음)."""
    for label in labels:
        matches = [c for c in inbox if c.get("name") == label]
        if len(matches) == 1:
            return (CONNECTED, label, str(matches[0]["id"]))
        if matches:
            return (AMBIGUOUS, label)
    return (NOT_FOUND, "·".join(labels))  # 화면: "접수 폴더 아래에 'A사·A기업·A' 폴더가 없습니다"


def pick_folder(
    shipper_id: str, inbox_items: list[dict], rules_dir: Path = RULES_DIR
) -> tuple[str, str] | tuple[str, str, str]:
    """서버 안에서만 쓰는 공개 함수(12/09, 자료 찾기 a3 model_docs용): 호출하는 쪽이 이미 읽은 접수 폴더 목록에서
    이 화주 폴더를 고른다. 드라이브를 더 부르지 않고 연결도 저장하지 않는다.
    → (connected, 이름, ID) | (not_found, 'A사·A기업·A') | (ambiguous, 이름). 화주가 없으면 AppError(404).
    1) 저장된 연결이 목록에 허용된 이름(A사·A기업·A)으로 있으면 그 폴더(A사 폴더가 따로 있어도)
    2) 아니면 [다시 불러오기]와 같은 순서로 찾기(A사 → A기업 → A, 여러 개면 고르지 않음).
    저장된 폴더가 목록에 안 보일 때(목록 상한 등)의 확인·연결 정리는 [다시 불러오기]·[검색 확인](resolve)이 한다."""
    labels = folder_labels(shipper_id, rules_dir)
    folders = [c for c in inbox_items if c.get("id") and c.get("mimeType") == drive.FOLDER_MIME]
    saved = folder_id_for(shipper_id, rules_dir)
    listed = next((c for c in folders if str(c["id"]) == saved), None) if saved else None
    if listed is not None and listed.get("name") in labels:
        return (CONNECTED, str(listed["name"]), str(listed["id"]))
    return _search(labels, folders)


def folder_id_for(shipper_id: str, rules_dir: Path = RULES_DIR) -> str | None:
    """서버 안에서만 쓰는 공개 함수: 연결된 폴더 ID. API 응답으로 내보내지 않는다.
    화주가 없거나(삭제됨) 저장된 이름이 지금 이 화주의 후보(A사·A기업·A)가 아니면 None."""
    try:
        labels = folder_labels(shipper_id, rules_dir)
    except AppError:
        return None
    entry = store.load()["folders"].get(shipper_id)
    if not entry or entry.get("label") not in labels or not entry.get("folder_id"):
        return None
    return str(entry["folder_id"])


def forget_locked(shipper_id: str) -> None:
    """화주 삭제 시 연결 항목을 지운다. 호출하는 쪽이 registry.locked() 안에서 부른다(잠금은 다시 걸 수 없음)."""
    data = store.load()
    if data["folders"].pop(shipper_id, None) is not None:
        store.save(data)


def place_reference_file(
    shipper_id: str,
    kind: str,
    model: str,
    record: str,
    approved,  # datetime.date | None
    name: str,
    data: bytes,
) -> dict:
    """공개 함수(A2 등록 서류 사본용, 12/10): 서류 1개를 저장된 '자료 폴더 검색 기준' 자리에 사본으로 둔다.
    {status: saved|already|pending|conflict|error, path, reason, file_id}. 연결 폴더 문제는 AppError(read_only_drive·
    shipper_folder_missing·shipper_folder_ambiguous). 내용은 reference_upload.place_file."""
    from app.a4_settings.drive_folders import reference_upload

    return reference_upload.place_file(shipper_id, kind, model, record, approved, name, data)
