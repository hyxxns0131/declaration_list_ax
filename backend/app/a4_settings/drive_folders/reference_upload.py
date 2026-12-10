"""Copy a confirmed batch of reference files to the configured Drive structure.

자료 폴더 구조(12/09 HS 1순위, JUJ): 연결된 화주 폴더 / 현품사진 및 한글표시 사항 /
- 검색 기준 '모델번호': {모델명}/ ({실적번호} 수입신고서.json, {모델명}.xlsx, 관련 자료, 정밀실적 {실적번호} (YYYY-MM-DD)/{실적번호} 시험성적서.json)
- 검색 기준 '실적번호': {실적번호}/ (수입신고서·시험성적서 JSON, 제품 PDF·사진·XLSX)
정밀실적 폴더 이름: 실제 A사 폴더 26개 중 22개가 '정밀 실적 {번호} (YYYY-MM-DD)', 2개가 '정밀실적 {번호} (YYYY-MM-DD)'(12/10 읽기만
확인). 새로 만들 때는 '정밀실적 {번호} (YYYY-MM-DD)', 이미 있는 폴더는 번호로 찾아 그대로 쓴다(날짜가 다르면 그 파일만 멈춤).
날짜 = 원본 서류의 실적 승인일(시험성적서 approval_date · 같이 고른 수입신고서 accepted_date · 등록된 실적 승인일)만.
화면 입력칸 없음(12/10 HS). 없거나 서로 다르면 그 파일만 '승인일 확인 필요'로 저장에서 뺀다. 추측·오늘 날짜로 채우지 않는다.
사본만 올린다(PC 파일·선적 원본은 그대로). 같은 내용(sha256)이면 '이미 배치됨'. 다른 내용의 같은 이름은 덮지 않는다.

여러 모델·실적 자동 분류(12/10 정정): 한 번에 고른 파일을 파일마다 분류한다(입력칸 하나를 전체에 쓰지 않음).
- 근거: JSON 내용(kind·receipt_no·models·model·approval_date) > 파일 이름(12자리 실적번호, 아는 모델명) > 등록 정보(이 화주의
  수입신고서·실적: 실적 → 모델·승인일). 근거끼리 다르거나 소속을 모르면 그 파일만 '담당자 확인 필요'(나머지는 계속).
- 담당자 지정(파일별·여러 파일 한꺼번에)은 JSON 내용과 다르면 받지 않는다(원본과 다른 자리에 두지 않음).
- 시험성적서 하나가 여러 모델이면 모델마다 정밀실적 폴더에 사본(실제 A사 구조: 같은 실적 폴더가 여러 모델 폴더에 있음,
  12/10 읽기만 확인 — 실적 5개 모두 2~12개 모델 폴더). 파일 수와 배치 작업 수를 따로 센다.
- 다른 화주에만 등록된 실적번호는 확인 필요(화주 섞임 방지).
Drive 통신 오류면 거기서 멈추고 남은 작업은 미처리. 진행 상태는 progress()(실제 처리한 작업 수만).
"""

import hashlib
import json
import mimetypes
import re
from dataclasses import dataclass, field
from datetime import date
from threading import Lock

import httpx

from app.a2_registry.drive_import.service import record_folder
from app.a3_judge.model_docs.service import MODEL_DOCS_DIR
from app.a4_settings.drive_folders import service as folders
from app.a4_settings.engine.service import folder_search_basis
from app.core.errors import AppError
from app.core.storage import drive

_LOCK = Lock()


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


# ── 자동 분류(12/10 정정) ───────────────────────────────────────────
DECL, REPORT, EXCEL, REF = "수입신고서", "시험성적서", "엑셀", "자료"
OK, NEED = "ok", "need_check"
REF_EXT = {"pdf", "png", "jpg", "jpeg"}
_REC_RE = re.compile(r"(?<!\d)(\d{12})(?!\d)")


@dataclass
class Registry:
    """이 화주의 등록 정보(A2 공개 함수에서 읽음). 실적 → 모델·승인일, 모델 → 실적."""

    record_models: dict[str, set[str]] = field(default_factory=dict)
    record_dates: dict[str, str] = field(default_factory=dict)
    model_records: dict[str, set[str]] = field(default_factory=dict)
    other_records: set[str] = field(default_factory=set)  # 다른 화주에만 등록된 실적번호


def registry(shipper_id: str) -> Registry:
    from app.a2_registry.products.service import products_for
    from app.a2_registry.records.service import list_records

    reg = Registry()
    for p in products_for(shipper_id):
        model, rec = str(p.get("model") or "").strip().upper(), str(p.get("receipt_no") or "")
        if model and _REC_RE.fullmatch(rec):
            reg.record_models.setdefault(rec, set()).add(model)
            reg.model_records.setdefault(model, set()).add(rec)
    mine = list_records(shipper_id)
    for r in mine:
        for model in r.products:
            m = model.strip().upper()
            if m:
                reg.record_models.setdefault(r.record_no, set()).add(m)
                reg.model_records.setdefault(m, set()).add(r.record_no)
        day = _json_date(r.approved_on)
        if day:
            reg.record_dates[r.record_no] = day.isoformat()
    own = {r.record_no for r in mine}
    reg.other_records = {r.record_no for r in list_records(None)} - own
    return reg


def _kind_by_name(name: str) -> str | None:
    n = re.sub(r"\s", "", name)
    if "시험성적서" in n or "검사성적서" in n:
        return REPORT
    if "수입신고서" in n:
        return DECL
    return None


def _models_of(*values: object) -> list[str]:
    out: list[str] = []
    for value in values:
        items = value if isinstance(value, list) else [value]
        for item in items:
            if isinstance(item, str) and item.strip() and item.strip().upper() not in out:
                out.append(item.strip().upper())
    return out


def _read_json(text: str | None) -> dict | None:
    """JSON 내용 → {kind, record, models, date}. 읽지 못하면 None."""
    if text is None:
        return None
    try:
        raw = json.loads(text)
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    data = raw["data"] if isinstance(raw.get("data"), dict) else raw
    kind = raw.get("kind") if raw.get("kind") in (DECL, REPORT) else None
    if not kind and "samples" in data:
        kind = REPORT
    rec = str(data.get("receipt_no") or "").strip()
    return {
        "has_receipt": "receipt_no" in data,
        "keys": sorted({*raw, *data} - {"data"}),
        "kind": kind,
        "record": rec,
        "models": _models_of(
            data.get("models"), raw.get("models"), raw.get("model"), data.get("model")
        ),
        "approval": _json_date(data.get("approval_date")),
        "accepted": _json_date(data.get("accepted_date")),
    }


def _names_models(stem: str, known: set[str]) -> list[str]:
    """파일 이름에 경계가 맞게 들어 있는 아는 모델명(RC-100은 RC-100S에 안 맞음)."""
    up = stem.upper()
    return sorted(m for m in known if re.search(rf"(?<![A-Z0-9]){re.escape(m)}(?![A-Z0-9])", up))


def _one(values: list[tuple[str, str]], what: str, problems: list[str]) -> tuple[str, str]:
    """[(값, 근거)] → 값이 하나면 (값, 근거). 다르면 확인 필요(고르지 않음)."""
    distinct = sorted({v for v, _ in values})
    if len(distinct) > 1:
        problems.append(f"{what} 근거가 서로 다름: " + ", ".join(f"{v}({s})" for v, s in values))
        return "", ""
    return (values[0][0], " · ".join(s for _, s in values)) if values else ("", "")


@dataclass
class _File:
    name: str
    kind: str
    models: list[str] = field(default_factory=list)
    record: str = ""
    approved: str = ""
    evidence: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    copy_name: str = ""
    targets: list[tuple[str, ...]] = field(
        default_factory=list
    )  # 현품사진… 아래 폴더 경로(파일 이름 제외)


def classify(basis: str | None, items: list[dict], reg: Registry) -> list[_File]:
    """파일마다 모델·실적·승인일과 근거, 배치 폴더를 정한다(Drive 안 봄). items: {name, text?, models?, record?, send?}
    text = JSON 파일 내용(그 밖은 없음). models·record = 담당자 지정(없으면 자동). 승인일은 원본에서만(지정 없음)."""
    if basis not in {"model", "record"}:
        raise AppError("basis_not_set", "자료 폴더 검색 기준을 먼저 저장하세요.", 409)
    parsed = [
        _read_json(i.get("text")) if i["name"].lower().endswith(".json") else None for i in items
    ]
    known: set[str] = set(reg.model_records)
    batch_records: dict[str, set[str]] = {}  # 같이 고른 JSON: 모델 → 실적
    batch_accepted: dict[str, set[str]] = {}  # 같이 고른 수입신고서: 실적 → 신고수리일
    for item, p in zip(items, parsed, strict=True):
        if item["name"].lower().endswith(".xlsx"):
            known.add(item["name"].rsplit(".", 1)[0].strip().upper())
        if p:
            known.update(p["models"])
            if _REC_RE.fullmatch(p["record"]):
                for m in p["models"]:
                    batch_records.setdefault(m, set()).add(p["record"])
                if p["accepted"] and (p["kind"] or _kind_by_name(item["name"])) == DECL:
                    batch_accepted.setdefault(p["record"], set()).add(p["accepted"].isoformat())
    out = [
        _classify_one(basis, i, p, reg, known, batch_records, batch_accepted)
        for i, p in zip(items, parsed, strict=True)
    ]
    _mark_collisions(out)
    return out


def _classify_one(
    basis: str,
    item: dict,
    p: dict | None,
    reg: Registry,
    known: set[str],
    batch_records: dict[str, set[str]],
    batch_accepted: dict[str, set[str]],
) -> _File:
    name = str(item["name"])
    stem, _, ext = name.rpartition(".")
    ext = ext.lower()
    problems: list[str] = []
    if not stem or not _segment(name):
        return _File(name, REF, problems=["파일 이름을 확인하세요"])
    is_json = ext == "json"
    if is_json:
        if p is None:
            return _File(name, DECL, problems=["JSON 내용을 읽지 못함 - 파일을 확인하세요"])
        by_name = _kind_by_name(name)
        if p["kind"] and by_name and p["kind"] != by_name:
            problems.append(f"서류 종류가 다름: 내용 {p['kind']}, 파일 이름 {by_name}")
        kind = p["kind"] or by_name
        if not kind:
            return _File(name, DECL, problems=["수입신고서·시험성적서인지 알 수 없음"])
        if not p["has_receipt"]:
            # 지원 형식(기존 도구·A2 등록과 같음): {kind, model, data: {receipt_no, …}} 또는 최상위 receipt_no.
            # 비슷한 이름의 칸(record_no 등)은 읽지 않는다 — 내용의 실적번호를 대조하지 못한 채 넘기지 않음(12/10).
            found = ", ".join(k for k in p["keys"] if k not in ("kind",))[:120]
            return _File(
                name,
                kind,
                problems=[
                    "지원하지 않는 JSON 형식: 실적번호 칸 receipt_no가 없음"
                    f"(이 파일의 칸: {found}). 기존 도구 형식 {{kind, model, data: {{receipt_no, …}}}}으로 만드세요"
                ],
            )
    elif ext == "xlsx":
        kind = EXCEL
    elif ext in REF_EXT:
        kind = REF
    else:
        return _File(name, REF, problems=[f"지원하지 않는 형식(.{ext})"])
    f = _File(name, kind, problems=problems)

    # 실적번호: JSON 내용 > 파일 이름 > (자료) 같이 고른 JSON·등록 정보의 모델 → 실적
    content_rec = p["record"] if p and _REC_RE.fullmatch(p["record"]) else ""
    if p and p["record"] and not content_rec:
        problems.append(f"JSON 실적번호가 12자리가 아님({p['record']})")
    name_recs = sorted(set(_REC_RE.findall(stem)))
    rec_sources = [(content_rec, "JSON 내용")] if content_rec else []
    if len(name_recs) > 1:
        problems.append("파일 이름에 실적번호가 여러 개")
    elif name_recs:
        rec_sources.append((name_recs[0], "파일 이름"))
    picked = str(item.get("record") or "").strip()
    if picked:
        if not _REC_RE.fullmatch(picked):
            problems.append("지정한 실적번호가 12자리가 아님")
        elif content_rec and picked != content_rec:
            problems.append(
                f"지정한 실적번호가 JSON 내용({content_rec})과 다름 - 파일을 확인하세요"
            )
        else:
            f.record, rec_note = picked, "담당자 지정"
    else:
        f.record, rec_note = _one(rec_sources, "실적번호", problems)

    # 모델: JSON 내용 > 파일 이름({모델}.xlsx·아는 모델명) > 등록 정보(실적 → 모델)
    content_models = p["models"] if p else []
    if kind == EXCEL:
        name_models = [stem.strip().upper()]
    else:
        name_models = _names_models(stem, known)
    picked_models = _models_of([m for m in (item.get("models") or []) if isinstance(m, str)])
    model_note = ""
    if picked_models:
        extra = [m for m in picked_models if content_models and m not in content_models]
        if extra:
            problems.append(
                f"지정한 모델 {', '.join(extra)}이(가) JSON 내용({', '.join(content_models)})에 없음"
            )
        else:
            f.models, model_note = picked_models, "담당자 지정"
    elif content_models:
        f.models, model_note = content_models, "JSON 내용"
        stray = [m for m in name_models if m not in content_models]
        if stray and kind != EXCEL:
            problems.append(
                f"모델 근거가 서로 다름: {', '.join(content_models)}(JSON 내용), {', '.join(stray)}(파일 이름)"
            )
    elif len(name_models) > 1:
        problems.append(f"파일 이름에 모델이 여러 개({', '.join(name_models)}) - 담당자 확인 필요")
    elif name_models:
        f.models, model_note = name_models, "파일 이름"
    elif is_json and f.record and reg.record_models.get(f.record):
        f.models, model_note = sorted(reg.record_models[f.record]), "등록 정보(실적 → 모델)"

    if not f.record and not is_json and len(f.models) == 1 and basis == "record":
        m = f.models[0]
        batch = batch_records.get(m, set())
        recs = batch or reg.model_records.get(m, set())
        where = "같이 고른 JSON" if batch else "등록 정보"
        if len(recs) == 1:
            f.record, rec_note = next(iter(recs)), f"{where}(모델 {m} → 실적)"
        elif len(recs) > 1:
            problems.append(
                f"모델 {m}의 실적이 여러 개({', '.join(sorted(recs))}) - 실적번호를 지정하세요"
            )
    if f.record and f.record in reg.other_records:
        problems.append(f"다른 화주에 등록된 실적번호({f.record}) - 화주를 확인하세요")

    # 승인일(모델번호 기준 시험성적서만 폴더 이름에 씀, 12/10 HS: 화면 입력칸 없음 — 원본에서만):
    # 시험성적서 JSON approval_date · 같이 고른 같은 실적 수입신고서 accepted_date · 등록된 실적 승인일.
    # 실적마다 그 실적의 날짜만 쓴다. 없거나 서로 다르면 그 파일만 '승인일 확인 필요'(오늘·임의 값으로 채우지 않음).
    if kind == REPORT and basis == "model":
        content_day = p["approval"].isoformat() if p and p["approval"] else ""
        sources = [(content_day, "시험성적서 JSON approval_date")] if content_day else []
        if f.record:
            sources += [
                (d, "같이 고른 수입신고서 accepted_date")
                for d in sorted(batch_accepted.get(f.record, set()))
            ]
            if reg.record_dates.get(f.record):
                sources.append((reg.record_dates[f.record], "등록된 실적 승인일"))
        if len({v for v, _ in sources}) > 1:
            problems.append(
                "승인일 확인 필요: 원본 날짜가 서로 다름("
                + ", ".join(f"{v} {s_}" for v, s_ in sources)
                + ")"
            )
        elif sources:
            f.approved = sources[0][0]
            f.evidence.append(f"승인일 {f.approved}: {' · '.join(s_ for _, s_ in sources)}")
    if f.record:
        f.evidence.insert(0, f"실적번호 {f.record}: {rec_note}")
    if f.models:
        f.evidence.insert(0, f"모델 {', '.join(f.models)}: {model_note}")
    for m in f.models:
        if not _segment(m):
            problems.append(f"모델명에 폴더에 쓸 수 없는 글자가 있음({m})")

    # 사본 이름: JSON은 '{실적번호} {종류}.json'(A2 등록 사본과 같은 규칙), 그 밖은 원래 이름
    f.copy_name = f"{f.record} {kind}.json" if is_json and f.record else name
    if problems:
        return f
    if basis == "record":
        if not f.record:
            problems.append("소속을 알 수 없음(실적번호 근거 없음) - 실적번호를 지정하세요")
        else:
            f.targets = [(MODEL_DOCS_DIR, f.record)]
        return f
    if not f.models:
        problems.append("소속을 알 수 없음(모델 근거 없음) - 모델을 지정하세요")
    elif kind == REPORT:
        if not f.record:
            problems.append("실적번호 확인 필요 - 지정하세요")
        elif not f.approved:
            problems.append(
                "승인일 확인 필요: 원본(시험성적서 approval_date·수입신고서 accepted_date)에 날짜가 없음"
            )
        else:
            folder = precise_dir(f.record, date.fromisoformat(f.approved))
            f.targets = [(MODEL_DOCS_DIR, m, folder) for m in f.models]
    else:
        f.targets = [(MODEL_DOCS_DIR, m) for m in f.models]
    return f


def _mark_collisions(files: list[_File]) -> None:
    """서로 다른 파일이 같은 폴더·같은 이름으로 가면 둘 다 확인 필요(어느 쪽도 고르지 않음)."""
    seen: dict[tuple[str, ...], list[_File]] = {}
    for f in files:
        for t in f.targets:
            seen.setdefault((*t, f.copy_name.casefold()), []).append(f)
    for group in seen.values():
        if len(group) > 1:
            for f in group:
                if not f.problems:
                    others = ", ".join(g.name for g in group if g is not f)
                    f.problems.append(f"같은 자리에 같은 이름으로 가는 다른 파일이 있음({others})")
    for f in files:
        if f.problems:
            f.targets = []


def _view(f: _File, paths: list[str]) -> dict:
    return {
        "name": f.name,
        "kind": f.kind,
        "models": f.models,
        "record": f.record,
        "approved": f.approved,
        "evidence": f.evidence,
        "copy_name": f.copy_name,
        "status": NEED if f.problems else "planned",
        "reason": " / ".join(f.problems),
        "targets": [
            {"path": path, "bundle": t[1], "status": "planned", "reason": ""}
            for path, t in zip(paths, f.targets, strict=True)
        ],
    }


def _summary(files: list[dict]) -> dict:
    """묶음 = 모델번호 기준이면 모델 폴더, 실적번호 기준이면 실적 폴더."""
    bundles: dict[str, set[str]] = {}
    for f in files:
        for t in f["targets"]:
            bundles.setdefault(t["bundle"], set()).add(f["name"])
    return {
        "file_count": len(files),
        "need_check": sum(1 for f in files if f["status"] == NEED),
        "targets": sum(len(f["targets"]) for f in files),
        "bundles": [{"label": k, "files": sorted(v)} for k, v in sorted(bundles.items())],
    }


def classify_only(shipper_id: str, items: list[dict]) -> dict:
    """자동 분류만(Drive 안 봄): 파일마다 근거·확인 필요·배치 예정 폴더(현품사진… 아래). 파일을 고를 때마다 부른다."""
    basis = folder_search_basis(shipper_id)
    if len({str(i["name"]).casefold() for i in items}) != len(items):
        raise AppError("invalid_files", "같은 이름의 파일이 있는지 확인하세요.", 422)
    files = classify(basis, items, registry(shipper_id))
    views = [_view(f, ["/".join((*t, f.copy_name)) for t in f.targets]) for f in files]
    return {"basis": basis, "key": "", "files": views, **_summary(views)}


def plan(
    shipper_id: str,
    items: list[dict],
    *,
    key: str | None = None,
    payloads: dict[str, bytes] | None = None,
) -> dict:
    """분류 → Drive 경로 확인(미리보기). payloads가 있으면 key가 같을 때 사본 저장.
    items = 고른 파일 전체(분류 근거: 같이 고른 JSON 등). send=False면 이미 배치한 파일 — 근거로만 쓰고 보내지 않는다.
    key는 보낼 파일(send이고 확인 필요 아님)의 목적지로 만든다. payloads: 파일 이름 → 내용(보낼 파일만).
    보낸 JSON은 받은 내용으로 다시 분류한다(미리보기 때 글자와 다르면 경로가 바뀌어 key가 맞지 않음)."""
    basis = folder_search_basis(shipper_id)
    if not items or len({str(i["name"]).casefold() for i in items}) != len(items):
        raise AppError("invalid_files", "파일을 선택하고 같은 이름이 있는지 확인하세요.", 422)
    if payloads is not None:
        items = [dict(i) for i in items]
        for i in items:
            if not i.get("send", True):
                continue
            data = payloads.get(i["name"], b"")
            if i["name"].lower().endswith(".json"):
                try:
                    i["text"] = data.decode("utf-8-sig")
                except UnicodeDecodeError:
                    i["text"] = None
    files = classify(basis, items, registry(shipper_id))
    sending = {i["name"] for i in items if i.get("send", True)}
    if payloads is not None:
        for f in files:
            if f.name in sending and not f.problems and not payloads.get(f.name):
                f.problems.append("비어 있는 파일")
                f.targets = []
    headers = folders._headers()
    with _LOCK:
        try:
            root, label = folders.write_target(shipper_id, headers)
            located: dict[str, list[tuple[str | None, tuple[str, ...]]]] = {}
            for f in files:
                try:
                    located[f.name] = [_path(root, t, headers) for t in f.targets]
                except AppError as e:  # 기존 정밀실적 폴더 날짜 다름 등: 그 파일만 확인 필요
                    f.problems.append(e.message)
                    f.targets = []
            views = [
                _view(
                    f,
                    ["/".join((label, *parts, f.copy_name)) for _, parts in located.get(f.name, [])]
                    if not f.problems
                    else [],
                )
                for f in files
            ]
            token = hashlib.sha256(
                json.dumps(
                    [
                        root,
                        basis,
                        [
                            (v["name"], [t["path"] for t in v["targets"]])
                            for v in views
                            if v["name"] in sending and v["status"] != NEED
                        ],
                    ],
                    ensure_ascii=False,
                ).encode()
            ).hexdigest()
            result = {"basis": basis, "key": token, "files": views, **_summary(views)}
            if payloads is None:
                return result
            if key != token:
                raise AppError(
                    "placement_changed", "배치 경로가 바뀌었습니다. 다시 확인하세요.", 409
                )
        except httpx.HTTPError:
            raise AppError(
                "drive_error",
                "Drive 저장을 확인하지 못했습니다. 경로를 확인한 뒤 다시 시도하세요.",
                502,
            ) from None
        return _save_each(
            shipper_id, token, root, files, located, views, payloads, headers, result, sending
        )


# 파일별 결과(12/10): saved = 새로 업로드, already = 같은 내용이 이미 있음, failed = 시도했지만 못 둠(이유 있음),
# skipped = Drive 통신 오류로 멈춰 시도하지 않음(미처리). 성공한 파일은 그대로 두고 실패·미처리만 다시 보내면 된다.
SAVED, ALREADY, FAILED, SKIPPED = "saved", "already", "failed", "skipped"
CONFLICT_REASON = "같은 이름의 다른 파일이 있어 덮어쓰지 않음"
STOPPED_REASON = "앞 파일에서 Drive 오류가 나 처리하지 않음"

# 진행 상태(실제 처리 개수만): '{화주}:{배치 key}' → {total, done, running}. 저장 요청이 도는 동안 화면이 조회한다.
_PROGRESS: dict[str, dict] = {}
_PROGRESS_LOCK = Lock()


def _progress_key(shipper_id: str, key: str) -> str:
    return f"{shipper_id}:{key}"


def _set_progress(shipper_id: str, key: str, **values: object) -> None:
    with _PROGRESS_LOCK:
        _PROGRESS.setdefault(_progress_key(shipper_id, key), {}).update(values)


def progress(shipper_id: str, key: str) -> dict:
    """저장 진행 상태 {total, done, running}. 시작 전·모르는 key면 total 0(숫자를 만들어 내지 않음)."""
    with _PROGRESS_LOCK:
        got = dict(_PROGRESS.get(_progress_key(shipper_id, key)) or {})
    return {
        "total": int(got.get("total", 0)),
        "done": int(got.get("done", 0)),
        "running": bool(got.get("running", False)),
    }


def _drive_reason(e: httpx.HTTPError) -> str:
    if isinstance(e, httpx.TimeoutException):
        return "Drive 응답을 받지 못함(올라갔을 수 있어 다시 시도하면 '이미 배치됨'으로 확인)"
    if isinstance(e, httpx.HTTPStatusError):
        return f"Drive 오류({e.response.status_code})"
    return f"Drive 통신 오류({type(e).__name__})"


def _save_each(
    shipper_id: str,
    key: str,
    root: str,
    files: list[_File],
    located: dict[str, list[tuple[str | None, tuple[str, ...]]]],
    views: list[dict],
    payloads: dict[str, bytes],
    headers: dict[str, str],
    result: dict,
    sending: set[str],
) -> dict:
    """배치 작업(파일 × 목적지)마다 확인 → 사본 업로드. 동명 다른 내용은 그 작업만 실패(덮지 않음),
    Drive 통신 오류면 멈추고 남은 작업은 미처리. 부르는 쪽(plan)이 _LOCK을 잡고 부른다."""
    jobs = [
        (f, view, target, loc)
        for f, view in zip(files, views, strict=True)
        if not f.problems and f.name in sending
        for target, loc in zip(view["targets"], located[f.name], strict=True)
    ]
    for _, _, target, _ in jobs:
        target.update(status=SKIPPED, reason=STOPPED_REASON)
    _set_progress(shipper_id, key, total=len(jobs), done=0, running=True)
    try:
        for i, (f, _, target, (parent, parts)) in enumerate(jobs):
            data = payloads[f.name]
            try:
                hit = _find(parent, f.copy_name, headers, directory=False) if parent else None
                if hit and hit.get("sha256Checksum") == hashlib.sha256(data).hexdigest():
                    target.update(status=ALREADY, reason="")
                elif hit:
                    target.update(status=FAILED, reason=CONFLICT_REASON)
                else:
                    folder, _ = _path(root, parts, headers, create=True)
                    _upload(folder, f.copy_name, data, headers)
                    target.update(status=SAVED, reason="")
            except AppError as e:  # 폴더 이름 겹침·날짜 다름 등: 그 작업만 실패
                target.update(status=FAILED, reason=e.message)
            except httpx.HTTPError as e:  # 통신 오류: 여기서 멈춘다(남은 작업은 미처리)
                target.update(status=FAILED, reason=_drive_reason(e))
                _set_progress(shipper_id, key, done=i + 1)
                break
            _set_progress(shipper_id, key, done=i + 1)
    finally:
        _set_progress(shipper_id, key, running=False)
    sent = [v for v in views if v["name"] in sending]
    for view in sent:
        states = {t["status"] for t in view["targets"]}
        if view["status"] == NEED:
            continue
        view["status"] = next((s for s in (FAILED, SKIPPED, SAVED) if s in states), ALREADY)
        view["reason"] = " / ".join(
            dict.fromkeys(t["reason"] for t in view["targets"] if t["reason"])
        )
    ops = [t["status"] for v in sent for t in v["targets"]]
    result.update(
        saved=ops.count(SAVED),
        already=ops.count(ALREADY),
        failed=ops.count(FAILED),
        skipped=ops.count(SKIPPED),
        files_by_status={
            s: sum(1 for v in sent if v["status"] == s)
            for s in (SAVED, ALREADY, FAILED, SKIPPED, NEED)
        },
    )
    return result
