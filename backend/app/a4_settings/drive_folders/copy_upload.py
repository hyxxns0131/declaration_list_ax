"""'자료 폴더 정리' 단순 사본 저장(12/11 HS): 사용자가 고른 목적지 하나에 고른 파일·폴더 전체를 그대로 복사한다. 담당: JUJ

- 목적지는 연결된 화주 폴더 바로 아래 기본 폴더 둘 중 하나: product = 현품사진 및 한글표시 사항 · shipping = 선적서류.
  결과물·처리완료에는 이 기능으로 두지 않는다(목적지 목록에 없음).
- 고른 목적지를 모든 파일에 똑같이 쓴다. [폴더 선택]은 '폴더/…/파일' 이름 그대로 = 폴더 이름·하위 구조 유지, 낱개 파일은 목적지 바로 아래.
- 파일 내용 자동 분류·B/L·모델·실적번호·승인일·다른 화주 실적 검사를 하지 않는다(목적지를 바꾸거나 저장을 막지 않음).
  가져오기·판단·실적 등록·처리완료 이동도 하지 않는다. 등록 자료·설정·확정값은 읽지도 바꾸지도 않는다.
- 같은 이름·같은 내용(sha256)은 다시 올리지 않고(이미 배치됨), 같은 이름·다른 내용은 덮어쓰지 않고 충돌로 둔다.
- 폴더 이름은 정확히 같은 이름(대소문자·앞뒤 공백만 무시)만 같은 폴더로 본다(정밀실적 표기 차이 등을 합치지 않는 단순 복사).
- 미리보기 key = 화주 폴더·목적지·파일별 경로·내용. 저장 때 다시 계산해 다르면(목적지·파일·Drive 상태 바뀜) 저장하지 않는다.
- 부분 실패: 충돌·이름 문제는 그 파일만 실패, Drive 통신 오류면 멈추고 남은 것은 미처리(다시 저장하면 이어서, 중복 없음).
- 진행 개수·결과 형식은 reference_upload와 같다(화면 공용)."""

import hashlib
import json

import httpx

from app.a3_judge.model_docs.service import MODEL_DOCS_DIR
from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.drive_folders import service as folders
from app.a4_settings.drive_folders import shipping_upload as shipping
from app.core.errors import AppError
from app.core.storage import drive

PRODUCT, SHIP = "product", "shipping"
DEST_DIRS = {PRODUCT: MODEL_DOCS_DIR, SHIP: shipping.SHIP_DIR}
PLANNED, ALREADY, CONFLICT, BAD = "planned", "already", "conflict", "bad_name"
BAD_NAME_REASON = "파일·폴더 이름에 Drive 경로로 쓸 수 없는 글자가 있음"


def _squash(text: str) -> str:
    return "".join(text.split()).casefold()


def _same(a: str, b: str) -> bool:
    return a.strip().casefold() == b.strip().casefold()


def _dest_dir(dest: str) -> str:
    if dest not in DEST_DIRS:
        raise AppError(
            "dest_required", "사본을 둘 목적지(현품사진 및 한글표시 사항·선적서류)를 고르세요.", 422
        )
    return DEST_DIRS[dest]


def _base_dir(root: str, name: str, headers: dict[str, str]) -> dict | None:
    """화주 폴더 바로 아래 목적지 기본 폴더(띄어쓰기만 다른 기존 폴더도 같은 폴더). 여러 개면 고르지 않는다."""
    hits = [
        c
        for c in refs._children(root, headers)
        if c.get("mimeType") == drive.FOLDER_MIME
        and _squash(str(c.get("name", ""))) == _squash(name)
    ]
    if len(hits) > 1:
        raise AppError(
            "base_folder_ambiguous", f"'{name}' 폴더가 여러 개라 고르지 않았습니다.", 409
        )
    return hits[0] if hits else None


def _child(parent: str, name: str, headers: dict[str, str], *, directory: bool) -> dict | None:
    """정확히 같은 이름의 항목 하나. 같은 이름이 여럿이거나 폴더/파일 종류가 다르면 충돌."""
    hits = [c for c in refs._children(parent, headers) if _same(str(c.get("name", "")), name)]
    if len(hits) > 1 or (hits and (hits[0].get("mimeType") == drive.FOLDER_MIME) != directory):
        raise AppError("destination_conflict", f"'{name}' 이름이 겹치는 항목이 있어 두지 않음", 409)
    return hits[0] if hits else None


def _walk(
    parent: str | None, parts: tuple[str, ...], headers: dict[str, str], *, create: bool = False
) -> str | None:
    """parent 아래 폴더 경로(정확한 이름). 없으면 None(create면 만든다)."""
    for part in parts:
        if parent is None:
            return None
        found = _child(parent, part, headers, directory=True)
        if not found and create:
            response = httpx.post(
                drive.API,
                headers=headers,
                params={"supportsAllDrives": "true"},
                timeout=30,
                json={"name": part, "mimeType": drive.FOLDER_MIME, "parents": [parent]},
            )
            response.raise_for_status()
            found = _child(parent, part, headers, directory=True)
            if not found:
                raise AppError("folder_not_confirmed", "생성한 폴더를 확인하지 못했습니다.", 502)
        parent = str(found["id"]) if found else None
    return parent


def _split(name: str) -> tuple[tuple[str, ...], str] | None:
    """'폴더/…/파일' → (폴더들, 파일 이름). 이름이 Drive 경로로 쓸 수 없으면 None."""
    parts = [p for p in name.replace("\\", "/").split("/")]
    if not parts or not all(refs._segment(p) for p in parts):
        return None
    return tuple(parts[:-1]), parts[-1]


def _view(name: str, path: str, status: str, reason: str, new: bool, dest: str) -> dict:
    """화면 공용 형식(ReferenceFileView). 배치 위치는 사용자 선택(직접 지정)."""
    return {
        "name": name,
        "kind": "사본",
        "models": [],
        "record": "",
        "approved": "",
        "evidence": [],
        "copy_name": name.rsplit("/", 1)[-1],
        "status": "need_check" if status in (CONFLICT, BAD) else "planned",
        "reason": reason,
        "group": "shipping" if dest == SHIP else "reference",
        "placement": dest,
        "placed_by": "manual",
        "place_why": "사용자가 고른 목적지",
        "conflict": status == CONFLICT,
        "copy_state": status,  # planned 새로 올림 · already 같은 이름·같은 내용 있음 · conflict 같은 이름·다른 내용 · bad_name
        "targets": [
            {
                "path": path,
                "bundle": path.rsplit("/", 1)[0] if "/" in path else path,
                "status": "planned",
                "reason": "",
                "new_folder": new,
            }
        ]
        if path and status not in (CONFLICT, BAD)
        else [],
    }


def plan(
    shipper_id: str,
    dest: str,
    items: list[dict],
    *,
    key: str | None = None,
    payloads: dict[str, bytes] | None = None,
) -> dict:
    """목적지 하나에 전체 사본: 미리보기(Drive 읽기만) 또는 key가 같을 때 저장.
    items: {name, sha256(내용, 화면이 계산), send}. payloads: 이름 → 내용(보낼 파일만, 저장 때)."""
    base_name = _dest_dir(dest)
    if not items or len({str(i["name"]).casefold() for i in items}) != len(items):
        raise AppError("invalid_files", "파일을 선택하고 같은 이름이 있는지 확인하세요.", 422)
    items = [dict(i) for i in items]
    if payloads is not None:  # 받은 내용으로 다시 계산(미리보기 때와 다르면 key가 달라 저장 안 함)
        for i in items:
            if i.get("send", True):
                i["sha256"] = hashlib.sha256(payloads.get(i["name"], b"")).hexdigest()
    sending = {str(i["name"]) for i in items if i.get("send", True)}
    headers = folders._headers()
    with refs._LOCK:
        try:
            root, label = folders.write_target(shipper_id, headers)
            base = _base_dir(root, base_name, headers)
            base_id = str(base["id"]) if base else None
            base_label = str(base["name"]) if base else base_name
            views: list[dict] = []
            plan_rows: list[tuple[dict, tuple[str, ...], str]] = []
            for i in items:
                name = str(i["name"])
                split = _split(name)
                if not split:
                    views.append(_view(name, "", BAD, BAD_NAME_REASON, False, dest))
                    continue
                dirs, file_name = split
                path = "/".join((label, base_label, *dirs, file_name))
                try:
                    parent = _walk(base_id, dirs, headers)
                    hit = _child(parent, file_name, headers, directory=False) if parent else None
                except AppError as e:
                    views.append(_view(name, path, CONFLICT, e.message, False, dest))
                    continue
                sha = str(i.get("sha256") or "")
                if hit and sha and hit.get("sha256Checksum") == sha:
                    state, reason = ALREADY, ""
                elif hit:
                    state, reason = CONFLICT, refs.CONFLICT_REASON
                else:
                    state, reason = PLANNED, ""
                views.append(_view(name, path, state, reason, parent is None, dest))
                if state != CONFLICT:
                    plan_rows.append((views[-1], dirs, file_name))
            token = hashlib.sha256(
                json.dumps(
                    [
                        root,
                        dest,
                        sorted(
                            (
                                v["name"],
                                v["targets"][0]["path"],
                                v["copy_state"],
                                next(
                                    (
                                        str(i.get("sha256") or "")
                                        for i in items
                                        if i["name"] == v["name"]
                                    ),
                                    "",
                                ),
                            )
                            for v, _, _ in plan_rows
                            if v["name"] in sending
                        ),
                    ],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            result = {
                "basis": "copy",
                "dest": dest,
                "dest_path": "/".join((label, base_label)),
                "key": token,
                "files": views,
                **refs._summary(views),
            }
            if payloads is None:
                return result
            if key != token:
                raise AppError(
                    "placement_changed",
                    "목적지나 Drive 상태가 바뀌었습니다. 미리보기를 다시 확인하세요.",
                    409,
                )
            if (
                base_id is None
            ):  # 목적지 기본 폴더가 없으면 정확한 이름으로 하나 만든다(띄어쓰기 변형은 위에서 이미 찾음)
                base_id = _walk(root, (base_name,), headers, create=True)
            if not base_id:
                raise AppError("folder_not_confirmed", "목적지 폴더를 확인하지 못했습니다.", 502)
        except httpx.HTTPError:
            raise AppError(
                "drive_error", "Drive를 확인하지 못했습니다. 잠시 뒤 다시 시도하세요.", 502
            ) from None
        return _save(shipper_id, token, base_id, plan_rows, payloads, headers, result, sending)


def _save(
    shipper_id: str,
    key: str,
    base_id: str,
    rows: list[tuple[dict, tuple[str, ...], str]],
    payloads: dict[str, bytes],
    headers: dict[str, str],
    result: dict,
    sending: set[str],
) -> dict:
    """파일마다: 폴더 만들기(없을 때) → 같은 이름 다시 확인 → 같은 내용이면 이미 배치됨, 다르면 충돌, 없으면 올림.
    통신 오류면 멈추고 남은 것은 미처리. 부르는 쪽이 _LOCK을 잡고 부른다."""
    jobs = [(v, dirs, name) for v, dirs, name in rows if v["name"] in sending]
    for v, _, _ in jobs:
        v["targets"][0].update(status=refs.SKIPPED, reason=refs.STOPPED_REASON)
    refs._set_progress(shipper_id, key, total=len(jobs), done=0, running=True)
    try:
        for n, (v, dirs, name) in enumerate(jobs):
            target, data = v["targets"][0], payloads[v["name"]]
            try:
                folder = _walk(base_id, dirs, headers, create=True)
                if not folder:
                    raise AppError(
                        "folder_not_confirmed", "생성한 폴더를 확인하지 못했습니다.", 502
                    )
                hit = _child(folder, name, headers, directory=False)
                if hit and hit.get("sha256Checksum") == hashlib.sha256(data).hexdigest():
                    target.update(status=refs.ALREADY, reason="")
                elif hit:
                    target.update(status=refs.FAILED, reason=refs.CONFLICT_REASON)
                elif not data:
                    target.update(status=refs.FAILED, reason="비어 있는 파일")
                else:
                    refs._upload(folder, name, data, headers)
                    target.update(status=refs.SAVED, reason="")
            except AppError as e:
                target.update(status=refs.FAILED, reason=e.message)
            except httpx.HTTPError as e:
                target.update(status=refs.FAILED, reason=refs._drive_reason(e))
                refs._set_progress(shipper_id, key, done=n + 1)
                break
            refs._set_progress(shipper_id, key, done=n + 1)
    finally:
        refs._set_progress(shipper_id, key, running=False)
    sent = [v for v in result["files"] if v["name"] in sending]
    for v in sent:
        if v["status"] == refs.NEED:
            continue
        t = v["targets"][0]
        v["status"], v["reason"] = t["status"], t["reason"]
    ops = [v["targets"][0]["status"] for v in sent if v["targets"]]
    result.update(
        saved=ops.count(refs.SAVED),
        already=ops.count(refs.ALREADY),
        failed=ops.count(refs.FAILED),
        skipped=ops.count(refs.SKIPPED),
        files_by_status={
            **{
                s: sum(1 for v in sent if v["status"] == s)
                for s in (refs.SAVED, refs.ALREADY, refs.FAILED, refs.SKIPPED)
            },
            # 충돌·이름 문제는 보내지 않은 파일도 센다(화면 결과 줄에 그대로)
            refs.NEED: sum(1 for v in result["files"] if v["status"] == refs.NEED),
        },
        conflicts=sum(1 for v in result["files"] if v.get("copy_state") == CONFLICT),
    )
    return result
