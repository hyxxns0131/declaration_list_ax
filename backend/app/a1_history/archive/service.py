"""A1-5 처리완료 이동 — 선적 건 폴더 1개를 연결된 화주 폴더 안 '처리완료'로 옮긴다. 담당: KHS (12/09 변경, 사용자 승인)

- 도착: 기업 설정에 연결된 화주 폴더(A4 drive_folders 공개 함수: 저장된 연결 우선, 없으면 A사 → A기업 → A) 안
  '처리완료'. 띄어쓰기만 다른 기존 '처리 완료'를 그대로 쓰고, 없으면 '처리완료'를 하나 만든다(base_child).
  예전 공용 '(AX 연습용) 처리완료/<화주ID>'는 더 쓰지 않는다. 그 안 과거 자료는 옮기지 않는다(일괄 이동 없음).
- 출발: 선적 건 폴더 이름('(AX 연습용) <B/L> <모델> 외' 또는 접두어 없는 이름)으로 찾는다 — ① 연결된 화주 폴더 바로 아래 ② 프로그램이 서류를 올린 곳
  (쓰기 드라이브 아래 '(AX 연습용) <화주ID>' 또는 '<화주ID>' 폴더 안, 서류 올리기 drive.upload 위치). 같은 폴더는 한 번만.
- 안전: 지우기·휴지통·복사 없음(부모만 바꾸는 이동 1번). 이미 처리완료에 같은 이름이 있으면
  - 출발 폴더가 없음 → already(이미 옮겨짐, 재시도 안전)
  - 출발 폴더도 있음 → conflict(옮기지 않음: 같은 이름 두 개가 생기거나 덮일 수 있음)
  출발 후보가 둘 이상이면 ambiguous(고르지 않음). 옮긴 뒤 부모를 다시 읽어 확인한다.
- 화주 폴더 없음·이름 겹침·로그인·권한·통신 오류는 status=error + 이유 코드(다른 곳으로 옮기지 않음).
- 폴더·파일 ID는 돌려주지 않는다(이름·상태·이유 코드만).
"""

import httpx

from app.a4_settings.drive_folders import service as drive_folders
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive

DONE_DIR = "처리완료"
MOVED = "moved"
ALREADY = "already"
MISSING = "missing"
CONFLICT = "conflict"
AMBIGUOUS = "ambiguous"
ERROR = "error"


class _Fail(Exception):
    def __init__(self, code: str):
        self.code = code


def _list(folder_id: str, h: dict[str, str]) -> list[dict]:
    try:
        return drive.list_children(folder_id, h)
    except httpx.HTTPStatusError as e:
        c = e.response.status_code
        raise _Fail(
            "google_login_required"
            if c == 401
            else "drive_permission_denied"
            if c == 403
            else "google_error"
        ) from None
    except httpx.HTTPError:
        raise _Fail("google_error") from None


def _folders_named(parent: str, names: tuple[str, ...], h: dict[str, str]) -> list[dict]:
    return [
        c
        for c in _list(parent, h)
        if c.get("mimeType") == drive.FOLDER_MIME and c.get("name") in names
    ]


def _names(label: str) -> tuple[str, ...]:
    """선적 건 폴더 이름 후보: 프로그램이 만든 '(AX 연습용) <B/L> <모델> 외'와 접두어 없는 이름."""
    return tuple(dict.fromkeys((drive.practice_name(label), label)))


def _sources(
    shipper_id: str, label: str, shipper_folder: str, h: dict[str, str]
) -> list[tuple[str, str]]:
    """출발 후보 [(폴더 ID, 지금 부모 ID)] — 연결 화주 폴더 바로 아래 → 프로그램 업로드 위치. 같은 ID는 한 번만."""
    found: dict[str, str] = {}
    for c in _folders_named(shipper_folder, _names(label), h):
        found.setdefault(str(c["id"]), shipper_folder)
    root = get_settings().drive_write_folder_id
    for top in _folders_named(root, (drive.practice_name(shipper_id), shipper_id), h):
        for c in _folders_named(str(top["id"]), _names(label), h):
            found.setdefault(str(c["id"]), str(top["id"]))
    return list(found.items())


def _patch_parent(folder_id: str, add: str, remove: str, h: dict[str, str]) -> None:
    try:
        r = drive.google_request(
            "PATCH",
            f"{drive.API}/{folder_id}",
            params={
                "addParents": add,
                "removeParents": remove,
                "fields": "id,parents",
                "supportsAllDrives": "true",
            },
            headers=h,
            timeout=30,
        )
    except httpx.HTTPError:
        raise _Fail("google_error") from None
    if r.status_code == 401:
        raise _Fail("google_login_required")
    if r.status_code == 403:
        raise _Fail("drive_permission_denied")
    if r.status_code >= 400:
        raise _Fail("google_error")
    parents = (r.json() or {}).get("parents") or []
    if add not in parents or remove in parents:  # 옮긴 결과를 응답으로 확인
        raise _Fail("not_confirmed")


def move_done(shipper_id: str, label: str, h: dict[str, str]) -> dict:
    """선적 건 폴더(label) → 연결 화주 폴더/처리완료. {status, reason}. status: moved·already·missing·conflict·ambiguous·error."""
    try:
        shipper_folder, _ = drive_folders.write_target(shipper_id, h)
        done = drive_folders.base_child(shipper_id, DONE_DIR, h)
        sources = _sources(shipper_id, label, shipper_folder, h)
        in_done = _folders_named(done, _names(label), h)
        if in_done:
            return {"status": CONFLICT if sources else ALREADY, "reason": ""}
        if not sources:
            return {"status": MISSING, "reason": ""}
        if len(sources) > 1:
            return {"status": AMBIGUOUS, "reason": ""}
        src, parent = sources[0]
        _patch_parent(src, done, parent, h)
        return {"status": MOVED, "reason": ""}
    except AppError as e:
        return {"status": ERROR, "reason": e.code}
    except _Fail as f:
        return {"status": ERROR, "reason": f.code}


def move_folder_done(shipper_id: str, folder_id: str, h: dict[str, str]) -> dict:
    """드라이브에서 가져온 선적 건 폴더(id를 앎) → 연결 화주 폴더/처리완료(12/11 LSY, PM 임시 권한).
    폴더 이름이 무엇이든(B/L·날짜·아무 이름) 옮긴다. 처리완료에 같은 이름이 이미 있으면 옮기지 않는다(conflict).
    지우기·복사 없음, 부모만 바꾼다. {status, reason}"""
    try:
        r = drive.google_request(
            "GET",
            f"{drive.API}/{folder_id}",
            params={"fields": "name,parents", "supportsAllDrives": "true"},
            headers=h,
            timeout=30,
        )
        _check(r)
        meta = r.json() or {}
        parents = [str(p) for p in meta.get("parents") or []]
        done = drive_folders.base_child(shipper_id, DONE_DIR, h)
        if done in parents:
            return {"status": ALREADY, "reason": ""}
        if len(parents) != 1:
            return {"status": AMBIGUOUS, "reason": ""}
        if _folders_named(done, (str(meta.get("name", "")),), h):
            return {"status": CONFLICT, "reason": ""}
        _patch_parent(folder_id, done, parents[0], h)
        return {"status": MOVED, "reason": ""}
    except AppError as e:
        return {"status": ERROR, "reason": e.code}
    except _Fail as f:
        return {"status": ERROR, "reason": f.code}
    except httpx.HTTPError:
        return {"status": ERROR, "reason": "google_error"}


def _done_folder(shipper_folder: str, h: dict[str, str]) -> str | None:
    """연결 화주 폴더 안 기존 '처리완료'('처리 완료' 포함) 폴더 id. 없으면 None(여기서 만들지 않음)."""
    hits = [
        c
        for c in _list(shipper_folder, h)
        if c.get("mimeType") == drive.FOLDER_MIME
        and "".join(str(c.get("name", "")).split()) == DONE_DIR
    ]
    return str(hits[0]["id"]) if len(hits) == 1 else None


def _check(r: httpx.Response) -> None:
    if r.status_code == 401:
        raise _Fail("google_login_required")
    if r.status_code == 403:
        raise _Fail("drive_permission_denied")
    if r.status_code >= 400:
        raise _Fail("google_error")


def _upload_into(parent: str, local, name: str, h: dict[str, str]) -> str:
    import json
    import mimetypes

    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    files = {
        "metadata": (
            "metadata",
            json.dumps({"name": name, "parents": [parent]}),
            "application/json; charset=UTF-8",
        ),
        "file": (name, local.read_bytes(), mime),
    }
    try:
        r = drive.google_request("POST", drive.UPLOAD, files=files, headers=h, timeout=120)
    except httpx.HTTPError:
        raise _Fail("google_error") from None
    _check(r)
    return str((r.json() or {}).get("id", ""))


def save_shipment(shipper_id: str, label: str, files: list[tuple], h: dict[str, str]) -> dict:
    """서류 올리기 원본 → 연결 화주 폴더 바로 아래 선적 건 폴더('(AX 연습용) <label>'). 12/10 HS 1순위(KHS 승인).
    files = [(로컬 경로, 드라이브 이름)]. {ok, legacy, reason, place(linked|done), saved, already}.
    - 같은 이름 선적 건 폴더가 연결 폴더 아래 있으면 그 폴더에 더한다. 이미 처리완료에 있으면 그 폴더에 더한다(새로 만들지 않아
      처리완료 이동 conflict를 만들지 않음). 둘 이상이면 고르지 않는다(ambiguous).
    - 같은 이름 파일은 다시 올리지 않는다(already). 지우기·덮기 없음.
    - 접수 드라이브가 읽기 전용이면 legacy=True(부르는 쪽이 예전 자리 drive.upload를 쓴다). 다른 연결 문제는 ok=False."""
    out = {"ok": False, "legacy": False, "reason": "", "place": "", "saved": 0, "already": 0}
    try:
        shipper_folder, _ = drive_folders.write_target(shipper_id, h)
    except AppError as e:
        if e.code == "read_only_drive":
            return {**out, "legacy": True}
        return {**out, "reason": e.code}
    try:
        names = _names(label)
        here = _folders_named(shipper_folder, names, h)
        done = _done_folder(shipper_folder, h)
        in_done = _folders_named(done, names, h) if done else []
        if len(here) + len(in_done) > 1:
            return {**out, "reason": AMBIGUOUS}
        if here:
            target, place = str(here[0]["id"]), "linked"
        elif in_done:
            target, place = str(in_done[0]["id"]), "done"
        else:
            try:
                r = drive.google_request(
                    "POST",
                    drive.API,
                    params={"supportsAllDrives": "true", "fields": "id"},
                    json={
                        "name": drive.practice_name(label),
                        "mimeType": drive.FOLDER_MIME,
                        "parents": [shipper_folder],
                    },
                    headers=h,
                    timeout=30,
                )
            except httpx.HTTPError:
                raise _Fail("google_error") from None
            _check(r)
            made = _folders_named(shipper_folder, names, h)
            if len(made) != 1:
                return {**out, "reason": "not_confirmed"}
            target, place = str(made[0]["id"]), "linked"
        have = {str(c.get("name", "")) for c in _list(target, h)}
        saved = already = 0
        for local, name in files:
            name = drive.practice_name(name)
            if name in have:
                already += 1
                continue
            _upload_into(target, local, name, h)
            have.add(name)
            saved += 1
        return {**out, "ok": True, "place": place, "saved": saved, "already": already}
    except _Fail as f:
        return {**out, "reason": f.code}
