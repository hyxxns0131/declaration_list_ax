"""Copy a confirmed batch of reference files to the configured Drive structure.

자료 폴더 구조(12/09 HS 1순위, JUJ): 연결된 화주 폴더 / 현품사진 및 한글표시 사항 /
- 검색 기준 '모델번호': {모델명}/ ({실적번호} 수입신고서.json, {모델명}.xlsx, 정밀실적 {실적번호} (YYYY-MM-DD)/{실적번호} 시험성적서.json)
- 검색 기준 '실적번호': {실적번호}/ (수입신고서·시험성적서 JSON, 제품 PDF·사진·XLSX)
정밀실적 폴더 이름: 실제 A사 폴더 26개 중 22개가 '정밀 실적 {번호} (YYYY-MM-DD)', 2개가 '정밀실적 {번호} (YYYY-MM-DD)'(12/10 읽기만
확인). 새로 만들 때는 '정밀실적 {번호} (YYYY-MM-DD)', 이미 있는 폴더는 번호로 찾아 그대로 쓴다(날짜가 다르면 멈춤).
날짜 = 원본 서류의 실적 승인일(시험성적서 approval_date·수입신고서 accepted_date) 또는 담당자가 원본에서 확인해 넣은 값. 추측하지 않는다.
사본만 올린다(PC 파일·선적 원본은 그대로). 같은 이름의 다른 파일은 덮지 않고 멈춘다. 같은 내용(sha256)이면 '이미 배치됨'.
"""

import hashlib
import json
import mimetypes
import re
from datetime import date
from threading import Lock

import httpx

from app.a2_registry.drive_import.service import record_folder
from app.a3_judge.history_lookup.model_key import same_model
from app.a3_judge.model_docs.service import MODEL_DOCS_DIR
from app.a4_settings.drive_folders import service as folders
from app.a4_settings.engine.service import folder_search_basis
from app.core.errors import AppError
from app.core.storage import drive

_LOCK = Lock()


def layout(
    basis: str | None, names: list[str], model: str, record: str, approved: date | None
) -> list[tuple[str, ...]]:
    if basis not in {"model", "record"}:
        raise AppError("basis_not_set", "자료 폴더 검색 기준을 먼저 저장하세요.", 409)
    if not names or len({name.casefold() for name in names}) != len(names):
        raise AppError("invalid_files", "파일을 선택하고 같은 이름이 있는지 확인하세요.", 422)
    if basis == "model" and not _segment(model):
        raise AppError("invalid_model", "확인한 모델명을 입력하세요.", 422)
    if (basis == "record" or any(n.lower().endswith(".json") for n in names)) and not re.fullmatch(
        r"[0-9]{12}", record
    ):
        raise AppError("invalid_record", "확인한 실적번호 12자리를 입력하세요.", 422)
    base = (MODEL_DOCS_DIR, model if basis == "model" else record)
    paths = []
    for name in names:
        stem, _, ext = name.rpartition(".")
        ext = ext.lower()
        if not stem or not _segment(name):
            raise AppError("invalid_name", "자료 파일명을 확인하세요.", 422)
        if ext == "json" and stem in {f"{record} 수입신고서", f"{record} 시험성적서"}:
            if basis == "model" and stem.endswith("시험성적서"):
                if approved is None:
                    raise AppError("date_required", "원본에서 확인한 실적 날짜를 입력하세요.", 422)
                paths.append((*base, precise_dir(record, approved), name))
                continue
        elif not (
            (basis == "model" and ext == "xlsx" and same_model(stem, model))
            or (basis == "record" and ext in {"pdf", "png", "jpg", "jpeg", "xlsx"})
        ):
            raise AppError("invalid_name", "파일명과 모델명·실적번호의 연결을 확인하세요.", 422)
        paths.append((*base, name))
    return paths


def precise_dir(record: str, approved: date) -> str:
    """새 정밀실적 폴더 이름(기존 A사 폴더 표기와 같은 날짜 모양)."""
    return f"정밀실적 {record} ({approved:%Y-%m-%d})"


def plan_parts(
    basis: str | None, kind: str, model: str, record: str, approved: date | None
) -> tuple[tuple[str, ...] | None, str]:
    """서류 1개(수입신고서·시험성적서)의 폴더 경로(현품사진… 아래) 또는 (None, 담당자 확인 이유). 순수 함수."""
    if basis not in {"model", "record"}:
        return None, "자료 폴더 검색 기준 미설정"
    rec = record if re.fullmatch(r"[0-9]{12}", record or "") else ""
    if basis == "record":
        return ((MODEL_DOCS_DIR, rec), "") if rec else (None, "실적번호 확인 필요")
    if not _segment(model or ""):
        return None, "모델명 확인 필요"
    base = (MODEL_DOCS_DIR, model.strip())
    if kind != "시험성적서":
        return base, ""
    if not rec:
        return None, "실적번호 확인 필요"
    if approved is None:
        return None, "실적 승인일 확인 필요"
    return (*base, precise_dir(rec, approved)), ""


def place_file(
    shipper_id: str,
    kind: str,
    model: str,
    record: str,
    approved: date | None,
    name: str,
    data: bytes,
    headers: dict[str, str] | None = None,
) -> dict:
    """프로그램이 이미 등록한 서류 1개를 저장된 기준 자리에 사본으로 둔다(A2 등록 서류 사본용).
    {status: saved|already|pending|conflict|error, path, reason, file_id}. 연결 폴더 문제는 AppError(read_only_drive 등)."""
    parts, why = plan_parts(folder_search_basis(shipper_id), kind, model, record, approved)
    if not parts:
        return {"status": "pending", "path": "", "reason": why, "file_id": ""}
    if not name or not _segment(name):
        return {"status": "pending", "path": "", "reason": "파일 이름 확인 필요", "file_id": ""}
    headers = headers or folders._headers()
    with _LOCK:
        try:
            root, label = folders.write_target(shipper_id, headers)
        except httpx.HTTPError as e:  # 연결 폴더를 읽다 통신 오류 → 등록은 그대로, 사본만 실패
            return {"status": "error", "path": "", "reason": type(e).__name__, "file_id": ""}
        try:
            parent, actual = _path(root, parts, headers)
            path = "/".join((label, *actual, name))
            hit = _find(parent, name, headers, directory=False) if parent else None
            if hit:
                same = hit.get("sha256Checksum") == hashlib.sha256(data).hexdigest()
                return {
                    "status": "already" if same else "conflict",
                    "path": path,
                    "reason": "" if same else "같은 이름의 다른 파일이 있어 두지 않음",
                    "file_id": str(hit.get("id", "")) if same else "",
                }
            parent, actual = _path(root, parts, headers, create=True)
            path = "/".join((label, *actual, name))
            file_id = _upload(parent, name, data, headers)
            return {"status": "saved", "path": path, "reason": "", "file_id": file_id}
        except AppError as e:
            return {"status": "conflict", "path": "", "reason": e.message, "file_id": ""}
        except httpx.HTTPError as e:
            return {"status": "error", "path": "", "reason": type(e).__name__, "file_id": ""}


def _upload(parent: str, name: str, data: bytes, headers: dict[str, str]) -> str:
    mime = mimetypes.guess_type(name)[0] or "application/octet-stream"
    response = httpx.post(
        drive.UPLOAD,
        headers=headers,
        timeout=120,
        files={
            "metadata": (
                "metadata",
                json.dumps({"name": name, "parents": [parent]}),
                "application/json",
            ),
            "file": (name, data, mime),
        },
    )
    response.raise_for_status()
    try:
        return str(response.json().get("id", ""))
    except ValueError:
        return ""


def _segment(value: str) -> bool:
    return bool(
        value.strip()
        and value not in {".", ".."}
        and not re.search(r'[\\/:*?"<>|\x00-\x1f]', value)
    )


def _children(parent: str, headers: dict[str, str]) -> list[dict]:
    params = {
        "q": f"'{parent}' in parents and trashed = false",
        "fields": "nextPageToken,files(id,name,mimeType,sha256Checksum)",
        "supportsAllDrives": "true",
        "includeItemsFromAllDrives": "true",
    }
    children: list[dict] = []
    while True:
        response = drive.google_request(
            "GET", drive.API, params=params, headers=headers, timeout=30
        )
        response.raise_for_status()
        page = response.json()
        children.extend(page.get("files", []))
        if not page.get("nextPageToken"):
            return children
        params["pageToken"] = page["nextPageToken"]


def _find(parent: str, name: str, headers: dict[str, str], *, directory: bool) -> dict | None:
    children = _children(parent, headers)
    hits = [item for item in children if item["name"].strip().casefold() == name.strip().casefold()]
    precise = record_folder(name) if directory else None
    if precise:
        hits = []
        for item in children:
            old = record_folder(item["name"])
            if old and old[0] == precise[0]:
                if old != precise:
                    raise AppError("date_conflict", "기존 정밀실적 폴더의 날짜를 확인하세요.", 409)
                hits.append(item)
    if len(hits) > 1 or (hits and (hits[0]["mimeType"] == drive.FOLDER_MIME) != directory):
        raise AppError("destination_conflict", "배치 위치에 이름이 겹치는 항목이 있습니다.", 409)
    return hits[0] if hits else None


def _path(
    root: str, parts: tuple[str, ...], headers: dict[str, str], *, create: bool = False
) -> tuple[str | None, tuple[str, ...]]:
    parent = root
    actual: list[str] = []
    for index, part in enumerate(parts):
        found = _find(parent, part, headers, directory=True)
        if not found and create:
            response = httpx.post(
                drive.API,
                headers=headers,
                params={"supportsAllDrives": "true"},
                timeout=30,
                json={"name": part, "mimeType": drive.FOLDER_MIME, "parents": [parent]},
            )
            response.raise_for_status()
            found = _find(parent, part, headers, directory=True)
            if not found:
                raise AppError("folder_not_confirmed", "생성한 폴더를 확인하지 못했습니다.", 502)
        if not found:
            return None, (*actual, *parts[index:])
        parent = found["id"]
        actual.append(found["name"])
    return parent, tuple(actual)


def _json_date(value: object) -> date | None:
    digits = re.sub(r"\D", "", str(value or ""))[:8]
    try:
        return (
            date(int(digits[:4]), int(digits[4:6]), int(digits[6:8])) if len(digits) == 8 else None
        )
    except ValueError:
        return None


def _check_json(
    name: str, data: bytes, model: str, record: str, approved: date | None = None
) -> None:
    if not name.lower().endswith(".json"):
        return
    try:
        parsed = json.loads(data)
    except ValueError:
        parsed = None
    if not isinstance(parsed, dict):
        raise AppError("invalid_json", "수입신고서·시험성적서 JSON을 확인하세요.", 422)
    if (number := parsed.get("receipt_no")) and str(number).strip() != record:
        raise AppError("record_mismatch", "JSON에 기록된 실적번호가 입력한 번호와 다릅니다.", 422)
    if model and isinstance(parsed.get("models"), list):
        models = {
            item.strip().upper()
            for item in parsed["models"]
            if isinstance(item, str) and item.strip()
        }
        if models and models != {model.strip().upper()}:
            raise AppError("model_mismatch", "JSON의 모델 연결을 담당자가 확인해야 합니다.", 422)
    written = _json_date(parsed.get("approval_date"))
    if approved and written and written != approved and "시험성적서" in name:
        raise AppError("date_mismatch", "시험성적서 JSON의 승인일이 입력한 날짜와 다릅니다.", 422)


def place(
    shipper_id: str,
    names: list[str],
    model: str,
    record: str,
    approved: date | None,
    *,
    key: str | None = None,
    payloads: list[bytes] | None = None,
) -> dict:
    basis = folder_search_basis(shipper_id)
    paths = layout(basis, names, model, record, approved)
    if payloads is not None:
        for name, data in zip(names, payloads, strict=True):
            if not data:
                raise AppError("empty_file", "비어 있는 자료 파일을 확인하세요.", 422)
            _check_json(name, data, model if basis == "model" else "", record, approved)
    headers = folders._headers()
    with _LOCK:
        try:
            root, label = folders.write_target(shipper_id, headers)
            located = [_path(root, path[:-1], headers) for path in paths]
            destinations = [
                "/".join((label, *parts, name))
                for (_, parts), name in zip(located, names, strict=True)
            ]
            token = hashlib.sha256(json.dumps([root, basis, destinations]).encode()).hexdigest()
            result = {"paths": destinations, "key": token, "saved": 0, "already": 0}
            if payloads is None:
                return result
            if key != token:
                raise AppError(
                    "placement_changed", "배치 경로가 바뀌었습니다. 다시 확인하세요.", 409
                )
            existing = []
            for (parent, _), name, data in zip(located, names, payloads, strict=True):
                hit = _find(parent, name, headers, directory=False) if parent else None
                if hit and hit.get("sha256Checksum") != hashlib.sha256(data).hexdigest():
                    raise AppError(
                        "destination_conflict",
                        "같은 이름의 다른 파일이 있어 배치를 중단했습니다.",
                        409,
                    )
                existing.append(bool(hit))
            for path, (_, parts), data, already in zip(
                paths, located, payloads, existing, strict=True
            ):
                if already:
                    result["already"] += 1
                    continue
                parent, _ = _path(root, parts, headers, create=True)
                _upload(parent, path[-1], data, headers)
                result["saved"] += 1
            return result
        except httpx.HTTPError:
            raise AppError(
                "drive_error",
                "Drive 저장을 확인하지 못했습니다. 경로를 확인한 뒤 다시 시도하세요.",
                502,
            ) from None
