"""기업 설정 '드라이브 접수 폴더': 폴더 목록(가명만)과 화주별 폴더 연결. 담당: JUJ (A4-1, 팀 보안 기준·협의 11/30)

- 드라이브 접수 폴더(DRIVE_INBOX_FOLDER_ID) 바로 아래 폴더만 본다. 조회만 한다(core/storage/drive.list_children, GET).
  폴더 생성·이동·삭제·다운로드는 하지 않는다(drive.folder_path·inbox_folders를 부르지 않는다).
- 원래 폴더 이름은 서버 밖으로 내보내지 않는다(API 응답·개발자 도구 노출 방지). 허용 목록과 같은 이름만 그대로 돌려준다.
  · 화주 가명 폴더: 등록된 화주 별칭 + '기업'(예: A기업)
  · 공용 폴더: RULES 11-1 드라이브 구조의 '처리완료'·'확인 필요' → 보이되 고를 수 없음
  · 그 밖: 이름 없이 순번만(미확인 폴더) → 고를 수 없음
  허용 목록 기준(별칭 + '기업')은 임시 기준(팀 협의 11/30).
- 연결: 각 화주는 자기 가명 폴더만 연결한다(A사 → A기업, C사 → C기업, 팀 협의 11/30).
  폴더 ID는 DATA_DIR/shipper_drive_folders.json(git 제외, store.py)에만 저장한다.
  폴더 ID·원래 폴더 이름·파일 이름은 API 응답·로그·오류 문구·audit에 넣지 않는다.
- 자동 접수(drive.inbox_folders)는 이 연결을 쓰지 않는다(팀 협의 11/30: 기존 접수 로직 유지).
  folder_id_for()는 서버 안에서만 쓰는 공개 함수로 둔다.
"""

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from app.a4_settings.drive_folders import store
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import registry
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive, google_auth

SYSTEM_FOLDERS = ("처리완료", "확인 필요")  # RULES 11-1 드라이브 폴더 구조의 공용 폴더
PSEUDONYM_SUFFIX = "기업"  # 임시 기준(팀 협의 11/30): 화주 별칭 + '기업' = 드라이브 화주 폴더 가명

SHIPPER = "shipper"
SYSTEM = "system"
UNKNOWN = "unknown"
_ORDER = {SHIPPER: 0, SYSTEM: 1, UNKNOWN: 2}

_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")  # shippers/service.py ID_RE와 같은 형식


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


def shipper_aliases(rules_dir: Path = RULES_DIR) -> set[str]:
    """살아 있는 화주(규칙 파일이 있는 화주)의 별칭."""
    reg = registry.load()["shippers"]
    seed = _seed(rules_dir)
    out: set[str] = set()
    for p in (rules_dir / "shippers").glob("*.json"):
        alias = _alias_of(p.stem, reg, seed)
        if alias:
            out.add(alias)
    return out


def own_label(shipper_id: str, rules_dir: Path = RULES_DIR) -> str:
    """이 화주가 연결할 수 있는 유일한 폴더 가명(별칭 + '기업'). 화주가 없거나 별칭이 없으면 오류."""
    if not _ID_RE.match(shipper_id) or not (rules_dir / "shippers" / f"{shipper_id}.json").exists():
        raise AppError("not_found", "화주 설정이 없습니다.", 404)
    alias = _alias_of(shipper_id, registry.load()["shippers"], _seed(rules_dir))
    if not alias:
        raise AppError("no_alias", "이 화주의 별칭이 없어 드라이브 폴더를 연결할 수 없습니다.", 409)
    return f"{alias}{PSEUDONYM_SUFFIX}"


def classify(names: list[str], aliases: set[str], own: str | None = None) -> list[dict]:
    """순수 함수: 폴더 이름 → 화면용 항목. 허용 목록에 없는 이름은 label=None(이름을 돌려주지 않는다).
    own(이 화주의 가명)을 주면 그 폴더만 고를 수 있고, 다른 화주 가명 폴더는 보이되 고를 수 없다."""
    allowed = {f"{a}{PSEUDONYM_SUFFIX}" for a in aliases}
    items: list[dict] = []
    for name in names:
        if name in allowed:
            items.append({"label": name, "kind": SHIPPER, "selectable": own is None or name == own})
        elif name in SYSTEM_FOLDERS:
            items.append({"label": name, "kind": SYSTEM, "selectable": False})
        else:
            items.append({"label": None, "kind": UNKNOWN, "selectable": False})
    items.sort(key=lambda x: (_ORDER[x["kind"]], x["label"] or ""))
    unknown = 0
    for it in items:
        if it["kind"] == UNKNOWN:
            unknown += 1
            it["index"] = unknown
    return items


def _inbox_folders() -> list[dict]:
    """접수 폴더 바로 아래 '폴더'만(id·name). 서버 안에서만 쓴다. 토큰 만료 시 google_auth의 정상 갱신 절차를 따른다."""
    folder_id = get_settings().drive_inbox_folder_id
    if not folder_id:
        raise AppError("folder_not_configured", "드라이브 접수 폴더가 설정되지 않았습니다.", 409)
    h = google_auth.headers()
    if not h:
        raise AppError("google_login_required", "구글 로그인이 필요합니다.", 409)
    try:
        children = drive.list_children(folder_id, h)
    except httpx.HTTPError as e:
        raise AppError(
            "google_error", f"드라이브 폴더 목록을 읽지 못했습니다({type(e).__name__}).", 502
        ) from None
    return [c for c in children if c.get("mimeType") == drive.FOLDER_MIME]


def list_folders(rules_dir: Path = RULES_DIR, shipper_id: str | None = None) -> dict:
    """접수 폴더 바로 아래 폴더 목록(가명만). shipper_id를 주면 그 화주의 가명 폴더만 고를 수 있다."""
    own = own_label(shipper_id, rules_dir) if shipper_id else None
    names = [str(c.get("name", "")) for c in _inbox_folders()]
    return {"folders": classify(names, shipper_aliases(rules_dir), own)}


def current_folder(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """저장된 연결(가명만). 드라이브를 부르지 않는다."""
    own_label(shipper_id, rules_dir)  # 화주 확인
    entry = store.load()["folders"].get(shipper_id)
    if not entry or not entry.get("folder_id"):
        return {"connected": False, "label": None}
    return {"connected": True, "label": entry.get("label")}


def select_folder(shipper_id: str, label: str, rules_dir: Path = RULES_DIR) -> dict:
    """자기 가명 폴더를 찾아 폴더 ID를 서버 파일에 저장한다. 응답은 가명만. 오류 문구에 받은 값·ID를 넣지 않는다."""
    own = own_label(shipper_id, rules_dir)
    if label != own:
        raise AppError("not_own_folder", "이 화주의 가명 폴더만 연결할 수 있습니다.", 400)
    matches = [c for c in _inbox_folders() if c.get("name") == own and c.get("id")]
    if not matches:
        raise AppError("folder_not_found", f"접수 폴더 아래에 '{own}' 폴더가 없습니다.", 404)
    if len(matches) > 1:
        raise AppError(
            "folder_ambiguous", f"'{own}' 이름의 폴더가 여러 개라 하나를 고를 수 없습니다.", 409
        )
    try:
        with registry.locked():
            # 드라이브 조회 사이에 화주가 삭제·변경됐을 수 있다(delete_shipper도 같은 잠금 안에서 파일을 옮긴다).
            # 잠금 안에서 화주 존재와 자기 가명을 다시 확인한다. 실패하면 저장하지 않고 오류(잠금은 풀린다).
            if own_label(shipper_id, rules_dir) != own:
                raise AppError("not_own_folder", "이 화주의 가명 폴더만 연결할 수 있습니다.", 400)
            data = store.load()
            data["folders"][shipper_id] = {
                "folder_id": str(matches[0]["id"]),
                "label": own,
                "saved_at": datetime.now().isoformat(timespec="seconds"),
            }
            store.save(data)
    except registry.LockTimeout:
        raise AppError(
            "busy", "다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None
    return {"connected": True, "label": own}


def folder_id_for(shipper_id: str, rules_dir: Path = RULES_DIR) -> str | None:
    """서버 안에서만 쓰는 공개 함수: 연결된 폴더 ID. API 응답으로 내보내지 않는다.
    화주가 없거나(삭제됨) 저장된 가명이 지금 자기 가명과 다르면 None(연결 정리 실패로 남은 항목을 쓰지 않음)."""
    try:
        own = own_label(shipper_id, rules_dir)
    except AppError:
        return None
    entry = store.load()["folders"].get(shipper_id)
    if entry and entry.get("label") != own:
        return None
    return str(entry["folder_id"]) if entry and entry.get("folder_id") else None


def forget_locked(shipper_id: str) -> None:
    """화주 삭제 시 연결 항목을 지운다. 호출하는 쪽이 registry.locked() 안에서 부른다(잠금은 다시 걸 수 없음)."""
    data = store.load()
    if data["folders"].pop(shipper_id, None) is not None:
        store.save(data)
