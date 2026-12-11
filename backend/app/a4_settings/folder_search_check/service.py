"""기업 설정 '자료 폴더 검색 기준' [검색 확인]: 저장된 기준으로 실제 드라이브 자료 폴더 검색이 되는지 한 번 확인한다.
담당: JUJ (12/07, 실패 이유 구분·연결 폴더 기준 12/09). 화면 문구는 이 응답(실제 검색 결과)만으로 정한다 —
설정 조회·저장 성공이나 테스트 결과로 정하지 않는다.

- 화주 폴더(12/09): [다시 불러오기]·[폴더 열기]와 같은 연결 폴더를 쓴다(drive_folders.resolve 공용).
  저장된 연결이 유효하면 그 폴더(A기업에 연결돼 있으면 A사 폴더가 따로 있어도 A기업), 없거나 유효하지 않으면
  A사 → A기업 → A로 다시 찾아 하나면 연결·저장, 여러 개면 고르지 않고 shipper_folder_ambiguous.
- 확인 범위: 연결 폴더의 자료 폴더('현품사진 및 한글표시 사항')에서 **저장된 기준의 폴더 1개**(이름순 첫 폴더)를 골라
  그 이름(모델번호 또는 실적번호)을 입력값으로 실제 검색 함수(a3_judge.model_docs.find_model_docs, LSY 공개 함수)를 부른다.
  - 'model': 실적번호 이름이 아닌 폴더 / 'record': 실적번호 이름 폴더(자료 폴더 안 → 없으면 화주 폴더 바로 아래, 검색 함수와 같은 범위).
  - 전체 폴더를 돌며 반복 조회하지 않는다(폴더 1개만). 다른 화주 폴더는 보지 않는다.
- 성공 = 검색 함수가 폴더를 찾음 + 돌려준 기준이 저장된 기준과 같음 + 찾은 폴더가 **연결 폴더 안에서 고른 바로 그 폴더**
  (폴더 ID로 비교, 서버 안에서만). 검색 함수가 다른 화주 폴더를 찾거나 화주 폴더를 못 찾으면 search_folder_differs.
  폴더를 찾은 것(folder_found)과 파일이 있는 것(file_count)은 따로 돌려준다(빈 폴더는 성공이지만 파일 0).
- 실패 이유(12/09, 실제 응답에 근거한 것만): 기준 미설정 · 접수 폴더 미설정 · 로그인 필요(토큰 없음·갱신 실패·401) ·
  권한 없음(403) · 통신 오류(그 밖 HTTP 오류·연결 실패) · 화주 폴더 없음/중복 · 자료 폴더 없음 · 기준에 맞는 폴더 없음 ·
  검색이 다른 폴더를 봄 · 검색이 못 찾음 · 다른 기준으로 찾음.
- 드라이브는 읽기만 한다(core drive.list_children = GET, 검색 함수도 읽기만). 연결 저장은 PC 파일(store)만.
  폴더·파일 ID·토큰·원래 폴더 이름은 응답에 넣지 않는다. label·candidates는 가명 기반 폴더 이름(A사·A기업·A)뿐.
  입력값(폴더 이름)은 core/masking으로 실제 화주명만 가려 보낸다. 화주명 목록이 없으면 이름을 보내지 않는다.
- 품목에 맞는 실적인지 판정하지 않는다. 폴더 검색이 되는지만 본다.
"""

import re

import httpx

from app.a3_judge.model_docs import service as model_docs
from app.a4_settings.drive_folders import service as drive_folders
from app.a4_settings.engine.service import folder_search_basis
from app.core import masking
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive, google_auth

OK = "ok"
BASIS_NOT_SET = "basis_not_set"
FOLDER_NOT_CONFIGURED = "folder_not_configured"
LOGIN_REQUIRED = "login_required"
PERMISSION_DENIED = "permission_denied"
DRIVE_ERROR = "drive_error"
BUSY = "busy"
SHIPPER_FOLDER_MISSING = "shipper_folder_missing"
SHIPPER_FOLDER_AMBIGUOUS = "shipper_folder_ambiguous"
SHIPPER_FOLDER_TAKEN = "shipper_folder_taken"  # 12/11: 맞는 폴더가 다른 화주에 연결됨
# 12/11: 자료가 든 폴더라 화주설정에서 확인 필요
SHIPPER_FOLDER_UNCONFIRMED = "shipper_folder_unconfirmed"
DOCS_FOLDER_MISSING = "docs_folder_missing"
NO_SAMPLE_FOLDER = "no_sample_folder"
SEARCH_FOLDER_DIFFERS = "search_folder_differs"
NOT_FOUND = "not_found"
MISMATCH = "mismatch"

# drive_folders 오류 코드 → 검색 확인 상태. 표에 없는 코드는 5xx면 통신 오류, 아니면 그 코드 그대로(화면은 기본 실패 문구)
_FROM_APP_ERROR = {
    "google_login_required": LOGIN_REQUIRED,
    "folder_not_configured": FOLDER_NOT_CONFIGURED,
    "drive_permission_denied": PERMISSION_DENIED,
    "folder_check_denied": PERMISSION_DENIED,
    "google_error": DRIVE_ERROR,
    "busy": BUSY,
}
_URL_ID = re.compile(r"/folders/([A-Za-z0-9_-]+)$")


class _Stop(Exception):
    def __init__(self, status: str):
        self.status = status


def _list(folder_id: str, h: dict[str, str]) -> list[dict]:
    """목록 읽기. 드라이브 응답 상태로만 나눈다: 401 로그인 필요 · 403 권한 없음 · 그 밖 HTTP·연결 오류 통신 오류."""
    try:
        return drive.list_children(folder_id, h)
    except httpx.HTTPStatusError as e:
        code = e.response.status_code
        raise _Stop(
            LOGIN_REQUIRED if code == 401 else PERMISSION_DENIED if code == 403 else DRIVE_ERROR
        ) from None
    except httpx.HTTPError:
        raise _Stop(DRIVE_ERROR) from None


def _folders(items: list[dict]) -> list[dict]:
    return [k for k in items if k.get("mimeType") == drive.FOLDER_MIME]


def _sample(
    basis: str, docs_kids: list[dict], shipper_folder: str, h: dict[str, str]
) -> dict | None:
    """저장된 기준의 폴더 1개(이름순 첫 번째). 'record'는 자료 폴더 안에 없을 때만 화주 폴더 바로 아래를 한 번 더 본다."""
    is_rec = lambda k: bool(model_docs.record_key(str(k.get("name", ""))))  # noqa: E731
    by_name = lambda k: str(k.get("name", ""))  # noqa: E731
    folders = _folders(docs_kids)
    if basis == "model":
        picked = sorted((k for k in folders if not is_rec(k)), key=by_name)
        return picked[0] if picked else None
    picked = sorted((k for k in folders if is_rec(k)), key=by_name)
    if not picked:
        picked = sorted((k for k in _folders(_list(shipper_folder, h)) if is_rec(k)), key=by_name)
    return picked[0] if picked else None


def _shown(name: str | None) -> str | None:
    names = masking.all_names()
    return masking.mask_text(name, names) if name and names else None


def _search_status(got: dict, sample_id: str, basis: str) -> str:
    """검색 함수 응답 → 상태. 응답에 적힌 것만 근거로 한다(이유 문구·찾은 폴더 주소)."""
    files = got.get("files") or []
    reason = str(got.get("reason", ""))
    found = bool(got.get("ok")) or (not files and "비어 있음" in reason)
    if not found:
        if "읽지 못함" in reason or "토큰 갱신 실패" in reason:
            return DRIVE_ERROR if "읽지 못함" in reason else LOGIN_REQUIRED
        if "미연결" in reason:
            return LOGIN_REQUIRED if "로그인" in reason else FOLDER_NOT_CONFIGURED
        # 연결 폴더 안에는 자료 폴더·기준 폴더가 있는데 검색 함수는 화주 폴더·자료 폴더를 못 찾음 = 다른 폴더를 봄
        if reason.startswith("화주 폴더 없음") or (reason.endswith("폴더 없음") and "/" in reason):
            return SEARCH_FOLDER_DIFFERS
        return NOT_FOUND
    m = _URL_ID.search(str(got.get("folder_url", "")))
    if (
        not m or m.group(1) != sample_id
    ):  # 같은 이름이라도 다른 화주 폴더(예: 연결은 A기업, 검색은 A사)
        return SEARCH_FOLDER_DIFFERS
    if got.get("basis") != basis:
        return MISMATCH
    return OK


def check(shipper_id: str) -> dict:
    """{status, ok, basis, sample_kind, sample, label, candidates, folder_found, returned_basis, file_count, empty}.
    status는 위 상수 중 하나. ok=True는 status='ok'일 때만. label = 연결(또는 중복)된 화주 폴더 이름(가명),
    candidates = 찾은 이름 후보(화주 폴더 없음일 때 'A사·A기업·A')."""
    basis = folder_search_basis(shipper_id)
    out: dict = {
        "status": "",
        "ok": False,
        "basis": basis,
        "sample_kind": basis,
        "sample": None,
        "label": None,
        "candidates": None,
        "folder_found": False,
        "returned_basis": None,
        "file_count": 0,
        "empty": False,
    }
    if basis is None:
        return {**out, "status": BASIS_NOT_SET}
    if not get_settings().drive_inbox_folder_id:
        return {**out, "status": FOLDER_NOT_CONFIGURED}
    if not drive.status()["ok"]:  # 접수 폴더는 위에서 봤으므로 남은 이유는 토큰 없음
        return {**out, "status": LOGIN_REQUIRED}
    h = google_auth.headers()
    if not h:  # 토큰 갱신 실패
        return {**out, "status": LOGIN_REQUIRED}
    try:
        found = drive_folders.resolve(shipper_id, h)
    except AppError as e:
        return {
            **out,
            "status": _FROM_APP_ERROR.get(e.code, DRIVE_ERROR if e.status >= 500 else e.code),
        }
    if found[0] == drive_folders.NOT_FOUND:
        return {**out, "status": SHIPPER_FOLDER_MISSING, "candidates": found[1]}
    if found[0] == drive_folders.AMBIGUOUS:
        return {**out, "status": SHIPPER_FOLDER_AMBIGUOUS, "label": found[1]}
    if found[0] == drive_folders.TAKEN:
        return {**out, "status": SHIPPER_FOLDER_TAKEN, "label": found[1]}
    if found[0] == drive_folders.CONFIRM:
        # 연결은 화주설정 [이 폴더 연결]에서만(여기서는 토큰을 보내지 않음)
        return {**out, "status": SHIPPER_FOLDER_UNCONFIRMED, "label": found[1]}
    _, label, folder_id = found  # type: ignore[misc]
    out["label"] = label
    try:
        docs = next(
            (
                k
                for k in _folders(_list(folder_id, h))
                if k.get("name") == model_docs.MODEL_DOCS_DIR
            ),
            None,
        )
        if not docs:
            return {**out, "status": DOCS_FOLDER_MISSING}
        sample = _sample(basis, _list(str(docs["id"]), h), folder_id, h)
    except _Stop as s:
        return {**out, "status": s.status}
    if not sample:
        return {**out, "status": NO_SAMPLE_FOLDER}
    name = str(sample.get("name", ""))
    out["sample"] = _shown(name)
    # 버튼을 누른 지금 드라이브 상태로 확인(LSY 12/09 자료 목록 10분 기억은 쓰지 않음, 찾은 결과는 그 기억에 다시 담긴다)
    got = model_docs.find_model_docs(
        shipper_id, name if basis == "model" else "", name if basis == "record" else "", fresh=True
    )
    status = _search_status(got, str(sample.get("id", "")), basis)
    files = got.get("files") or []
    found_folder = status in (OK, MISMATCH)
    out.update(
        folder_found=found_folder,
        returned_basis=got.get("basis") if found_folder else None,
        file_count=len(files) if found_folder else 0,
    )
    return {**out, "status": status, "ok": status == OK, "empty": status == OK and not files}
