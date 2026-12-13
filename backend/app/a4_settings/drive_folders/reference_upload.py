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
- 다른 화주에만 등록된 실적번호는 확인 필요(화주 섞임 방지). 개발·프로토타입 모드(APP_ENV가 rules/customs_code.json dev_envs)에서만
  담당자가 배치 위치·모델·실적번호를 확인(other_ok)하면 경고로 두고 지금 화주 폴더에 사본만 저장한다(12/11). 실적의 화주 소속·DB·확정값은
  바꾸거나 승계하지 않는다. 운영 모드는 그대로 막는다. 분류·미리보기·저장 모두 classify() 한 곳(_owner_check)에서 정한다.
Drive 통신 오류면 거기서 멈추고 남은 작업은 미처리. 진행 상태는 progress()(실제 처리한 작업 수만).

선적서류 함께 올리기(12/10 HS): JSON이 아닌 파일은 먼저 내용으로 선적서류인지 본다(shipping_upload — 파일 이름만으로 정하지 않음).
선적서류면 B/L 폴더로, 아니면 아래 참고자료 분류 그대로. B/L을 못 찾거나 후보가 여럿이면 그 파일만 확인 필요(담당자가 B/L을
고르거나 입력). 저장 때는 받은 파일 내용으로 다시 확인한다.
접수 경로(12/11 HS): 화주 폴더 / 선적서류 / {B/L 폴더} / 내부 파일. [폴더 선택]으로 고른 파일(이름에 '폴더/…/파일' 경로)은
B/L 폴더 묶음 단위로 B/L을 정하고(묶음 안 서류 내용·등록 정보), 묶음 안 모든 파일·하위 폴더를 그 구조 그대로 둔다(묶음 안 JSON·사진도
참고자료로 나누지 않음). 확정하지 못하면 그 묶음만 확인 필요. 같은 B/L 폴더는 선적서류 안·예전 자리(화주 폴더 바로 아래)에서
찾아 재사용하고, 후보가 여럿이면 고르지 않는다. 처리완료로 옮기는 것은 a1_history/archive(완료 조건) 그대로.

배치 위치 판단(12/11 보완): [폴더 선택]으로 고른 파일도 무조건 선적서류로 보지 않고 파일마다 근거로 나눈다.
- 강한 근거(내용): 수입신고서·시험성적서 JSON 내용(kind·samples, receipt_no 칸)이나 PDF·엑셀 제목(수입신고서·시험성적서)
  → '현품사진 및 한글표시 사항', CI·PL·B/L·C/O·입고리스트 제목 → '선적서류'.
- 약한 근거(강한 근거가 없는 파일만): 폴더·파일 이름의 아는 모델명(등록 정보·같이 고른 JSON), 내용에 적힌 아는 모델 코드,
  같은 폴더(가장 가까운 상위 폴더)의 강한 근거 종류. 파일 이름·확장자·JSON이라는 이유만으로 정하지 않는다.
- 근거가 없거나 양쪽 근거가 섞이면 그 파일만 '확인 필요'(나머지는 계속). 현품사진 쪽 파일은 모델(또는 실적) 폴더 기준으로
  내부 폴더 구조를 그대로 둔다(예: 모델 폴더 / 정밀 실적 … / 시험성적서.json). 정밀실적 폴더 이름의 번호·날짜가 원본과 다르면 확인 필요.
- 담당자 '배치 위치 직접 지정'(item.place = product | shipping, 파일·묶음마다): 강한 근거와 반대면 이유를 보이고
  재확인(place_force)해야 받는다. 지정해도 필수 정보(모델·실적번호 / B/L), 다른 화주 실적·B/L, 같은 이름 충돌 검사는 그대로.
- 저장 자리는 연결된 화주 폴더 아래 '현품사진 및 한글표시 사항' 또는 '선적서류'뿐이다(결과물·처리완료에는 새로 두지 않음).
"""

import hashlib
import json
import mimetypes
import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import date
from threading import Lock

import httpx

from app.a2_registry.drive_import.service import record_folder
from app.a3_judge.model_docs.service import MODEL_DOCS_DIR
from app.a4_settings.drive_folders import service as folders
from app.a4_settings.drive_folders import shipping_upload as shipping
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
    )  # 현품사진… 아래 폴더 경로(파일 이름 제외). 선적서류는 (B/L,) = 화주 폴더 바로 아래
    group: str = "reference"  # reference | shipping
    bl: str = ""
    bl_options: list[str] = field(default_factory=list)
    folder: str = ""  # [폴더 선택] 묶음(고른 폴더 안 B/L 폴더 경로). 빈 값 = 낱개 파일
    sub: tuple[str, ...] = ()  # 묶음 안 하위 폴더(구조 그대로)
    bl_folder: str = ""  # 미리보기: 실제 B/L 폴더 경로(화주 폴더부터)
    bl_folder_new: bool = False
    place_note: str = ""
    placement: str = ""  # product | shipping | unknown (12/11)
    placed_by: str = "auto"  # auto | manual
    place_why: str = ""  # 배치 위치 근거 한 줄
    conflict: bool = False  # 직접 지정이 원본 내용과 반대 → 재확인 필요
    bundle_key: str = ""  # 화면 [지정] 묶음 단위(같은 묶음끼리만 같이 지정)
    other_owner: bool = False  # 다른 화주에만 등록된 실적번호(12/11, _owner_check)
    owner_warned: bool = False  # 개발·프로토타입 모드에서 담당자 확인으로 경고만 남김
    owner_confirmable: bool = False  # 프로토타입 모드: 담당자 확인으로 풀 수 있음


def _base(name: str) -> str:
    """'폴더/…/파일' → 파일 이름."""
    return name.rsplit("/", 1)[-1]


def _shipping_of(item: dict) -> tuple[str | None, list[str], list[str], dict | None]:
    """JSON이 아닌 파일: 내용 확인 결과(sha256) → (선적서류 종류 또는 None=참고자료, 확인 필요, 근거, 확인 결과).
    sha256이 없으면(내용 확인 전 화면) 기존 참고자료 분류. 서버에 확인 결과가 없으면 확인 필요(다시 고르기)."""
    name = _base(str(item["name"]))
    if name.lower().endswith(".json") or not item.get("sha256"):
        return None, [], [], None
    insp = shipping.cached(str(item["sha256"]))
    if insp is None:
        return "?", ["파일 내용을 확인하지 못함 - 파일을 다시 고르세요"], [], None
    t, problems, evidence = shipping.doc_type(name, insp)
    return t, problems, evidence, insp


def _bl_registry(shipper_id: str) -> shipping.BlRegistry:
    return shipping.bl_registry(shipper_id)


PRODUCT, SHIP, UNKNOWN = "product", "shipping", "unknown"
PLACE_LABEL = {PRODUCT: MODEL_DOCS_DIR, SHIP: shipping.SHIP_DIR}
_PRODUCT_CONTENT = {"IMPORT_DECL": DECL, "TEST_REPORT": REPORT}
_NO_INSP = {
    "sha256": "",
    "content": [],
    "bl_no": "",
    "invoice_no": "",
    "ocr": False,
    "read_failed": False,
    "_text": "",
    "_nums": {"bl": [], "invoice": [], "other": [], "models": []},
}


@dataclass
class _Role:
    """파일 1개의 배치 위치 판단: role(product|shipping|unknown), 근거, 확인 필요 이유, 직접 지정 여부, 내용과 반대인지."""

    role: str
    why: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    manual: bool = False
    conflict: bool = False
    strong: str = ""  # 강한(내용) 근거 종류: product | shipping | ''


def _squash_up(text: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def _strong(item: dict, s: tuple, p: dict | None) -> tuple[str, list[str]]:
    """내용 근거만 → ('product'|'shipping'|'', 근거). 파일 이름·확장자만으로는 정하지 않는다."""
    t, _problems, evidence, insp = s
    base = _base(str(item["name"]))
    prod: list[str] = []
    if p and p["kind"]:
        prod.append(f"JSON 내용이 {p['kind']}")
    elif p and p["has_receipt"] and _kind_by_name(base):
        prod.append(f"JSON에 실적번호 칸(receipt_no)이 있고 파일 이름이 {_kind_by_name(base)}")
    kinds = {k for k, _ in (insp or {}).get("content", [])}
    if kinds & set(_PRODUCT_CONTENT) and not kinds & set(shipping.SHIPPING):
        prod.append(
            "내용 제목이 "
            + "·".join(_PRODUCT_CONTENT[k] for k in sorted(kinds & set(_PRODUCT_CONTENT)))
        )
    ship = t not in (None, "?") and bool(evidence)
    if prod and not ship:
        return PRODUCT, prod
    if ship and not prod:
        return SHIP, [f"내용이 {shipping.kind_label(t)}"]
    return "", []


def _known_models(items: list[dict], parsed: list[dict | None], reg: Registry) -> set[str]:
    known = set(reg.model_records)
    for item, p in zip(items, parsed, strict=True):
        if p:
            known.update(p["models"])
        known.update(_models_of([m for m in (item.get("models") or []) if isinstance(m, str)]))
    return {m for m in known if m}


def _roles(
    items: list[dict], ship: list[tuple], parsed: list[dict | None], reg: Registry
) -> list[_Role]:
    """파일마다 배치 위치(현품사진 및 한글표시 사항 / 선적서류 / 확인 필요)와 근거. 담당자 지정(place)도 여기서 받는다."""
    known = _known_models(items, parsed, reg)
    strong = [_strong(i, s, p) for i, s, p in zip(items, ship, parsed, strict=True)]
    dirs = [str(i["name"]).split("/")[:-1] for i in items]
    out: list[_Role] = []
    for n, (item, s) in enumerate(zip(items, ship, strict=True)):
        kind, why = strong[n]
        if kind:
            r = _Role(kind, why=why, strong=kind)
        elif not dirs[
            n
        ]:  # 낱개 파일: 기존 규칙(내용으로 선적서류가 아니면 참고자료 분류에서 모델·실적 근거를 본다)
            r = _Role(SHIP if s[0] is not None else PRODUCT)
            if s[0] is not None and s[0] != "?":
                r.why = ["파일 이름·B/L 표기로 선적서류로 봄(내용 확인 필요)"]
        else:
            r = _weak_role(n, items, ship, strong, dirs, known)
        _apply_place(item, r)
        out.append(r)
    return out


def _weak_role(
    n: int,
    items: list[dict],
    ship: list[tuple],
    strong: list[tuple[str, list[str]]],
    dirs: list[list[str]],
    known: set[str],
) -> _Role:
    """[폴더 선택] 파일 중 내용 근거가 없는 것: 이름의 아는 모델·내용의 모델 코드·같은 폴더의 강한 근거로 정한다."""
    t, _problems, _evidence, insp = ship[n]
    name = _base(str(items[n]["name"]))
    prod: list[str] = []
    shipv: list[str] = []
    seg_models = [d.strip() for d in dirs[n] if d.strip().upper() in known]
    if seg_models:
        prod.append(f"폴더 이름이 아는 모델({seg_models[0]})")
    name_models = _names_models(name.rpartition(".")[0] or name, known)
    if name_models and not seg_models:
        prod.append(f"파일 이름에 아는 모델({', '.join(name_models)})")
    if t not in (None, "?"):
        shipv.append(f"{shipping.kind_label(t)} 단서(파일 이름·B/L 표기, 내용 제목 없음)")
    # 같은 폴더: 자기 폴더부터 위로, 강한 근거가 있는 가장 가까운 폴더의 종류
    mixed = ""
    for depth in range(len(dirs[n]), 0, -1):
        prefix = dirs[n][:depth]
        kinds = {
            strong[k][0]
            for k in range(len(items))
            if k != n and strong[k][0] and dirs[k][:depth] == prefix
        }
        if kinds:
            where = "/".join(prefix)
            if kinds == {PRODUCT}:
                prod.append(f"같은 폴더({where})에 수입신고서·시험성적서가 있음")
            elif kinds == {SHIP}:
                shipv.append(f"같은 폴더({where})에 선적서류가 있음")
            else:
                mixed = where
            break
    # 내용의 모델 코드는 선적서류(CI·B/L 품목 줄)에도 늘 적히므로, 선적서류 단서가 하나도 없을 때만 현품사진 근거로 쓴다
    text = (insp or {}).get("_text") or ""
    in_text = sorted(m for m in known if len(_squash_up(m)) >= 5 and _squash_up(m) in text)
    if in_text and not shipv and not prod:
        prod.append(f"내용에 아는 모델 코드({', '.join(in_text[:3])})")
    if prod and not shipv:
        return _Role(PRODUCT, why=prod)
    if shipv and not prod:
        return _Role(SHIP, why=shipv)
    if t == "?":
        return _Role(UNKNOWN, problems=["파일 내용을 확인하지 못함 - 폴더를 다시 고르세요"])
    if mixed and not prod and not shipv:
        return _Role(
            UNKNOWN,
            problems=[
                f"배치 위치 근거가 섞임: 같은 폴더({mixed})에 현품사진 자료와 선적서류가 함께 있어 이 파일이 어느 쪽인지 모름"
                " - [지정]에서 배치 위치를 고르세요"
            ],
        )
    if prod and shipv:
        return _Role(
            UNKNOWN,
            problems=[
                "배치 위치 근거가 섞임: 현품사진("
                + "; ".join(prod)
                + "), 선적서류("
                + "; ".join(shipv)
                + ") - [지정]에서 배치 위치를 고르세요"
            ],
        )
    return _Role(
        UNKNOWN,
        problems=[
            "현품사진 자료인지 선적서류인지 근거가 없음(파일 이름·확장자만으로 정하지 않음) - [지정]에서 배치 위치를 고르세요"
        ],
    )


def _apply_place(item: dict, r: _Role) -> None:
    """담당자 '배치 위치 직접 지정'. 내용 근거와 반대면 재확인(place_force) 전에는 받지 않는다."""
    place = str(item.get("place") or "")
    if place not in (PRODUCT, SHIP):
        return
    if r.strong and r.strong != place:
        if not item.get("place_force"):
            r.role, r.manual, r.conflict = place, True, True
            r.problems = [
                f"직접 지정({PLACE_LABEL[place]})이 원본 내용과 다름: {'; '.join(r.why)}"
                " - 내용을 확인한 뒤 '내용과 달라도 이 위치에 둠'을 체크하세요"
            ]
            return
        r.why = [f"직접 지정(원본 내용은 다름: {'; '.join(r.why)} - 담당자 재확인)"]
    else:
        r.why = ["직접 지정"] + ([f"자동 판단: {'; '.join(r.why)}"] if r.why else [])
    r.role, r.manual, r.problems = place, True, []


def prototype_mode() -> bool:
    """개발·프로토타입 모드인지: APP_ENV가 rules/customs_code.json의 dev_envs(신규 화주 등록 개발 모드와 같은 기준)."""
    from app.a4_settings.shippers import identity
    from app.a4_settings.shippers.service import code_config
    from app.core.config import get_settings

    try:
        return identity.is_dev(get_settings().app_env, code_config())
    except (OSError, ValueError):
        return False  # 설정을 못 읽으면 운영처럼 막는다


OWNER_WARN = "⚠ 경고: 다른 화주에 등록된 실적번호({rec}) - 개발·프로토타입 모드라 담당자 확인 후 지금 화주 폴더에 사본만 저장(실적 소속·등록 자료는 그대로)"


def _owner_check(f: _File, item: dict, proto: bool) -> None:
    """다른 화주에만 등록된 실적번호. 운영: 확인 필요(차단). 개발·프로토타입: 담당자 확인(other_ok) 전엔 확인 필요, 확인하면 경고만.
    다른 검증(승인일·동명 충돌·권한·B/L)은 그대로 — 이 검사 하나만 경고로 바꾼다. 등록 자료는 읽기만 한다."""
    if not f.other_owner:
        return
    if not proto:
        f.problems.append(f"다른 화주에 등록된 실적번호({f.record}) - 화주를 확인하세요")
    elif not item.get("other_ok"):
        f.owner_confirmable = True
        f.problems.append(
            f"다른 화주에 등록된 실적번호({f.record}) - 개발·프로토타입 모드: 배치 위치·모델·실적번호를 확인한 뒤 "
            "'확인함'을 체크하면 경고로 두고 지금 화주 폴더에 사본만 저장합니다"
        )
    else:
        f.owner_warned = True
        f.evidence.insert(0, OWNER_WARN.format(rec=f.record))


def classify(
    basis: str | None,
    items: list[dict],
    reg: Registry,
    bl_reg: Callable[[], shipping.BlRegistry] | None = None,
) -> list[_File]:
    """파일마다 배치 위치·모델·실적·승인일·B/L과 근거, 배치 폴더를 정한다(Drive 안 봄).
    items: {name, text?, models?, record?, send?, sha256?, bl?, place?, place_force?}. text = JSON 파일 내용.
    models·record·bl·place = 담당자 지정(없으면 자동). 승인일은 원본에서만(지정 없음). bl_reg = 등록된 선적 건(필요할 때만)."""
    ship = [_shipping_of(i) for i in items]
    parsed = [
        _read_json(i.get("text")) if _base(str(i["name"])).lower().endswith(".json") else None
        for i in items
    ]
    roles = _roles(items, ship, parsed, reg)
    in_folder = ["/" in str(i["name"]) for i in items]
    if any(r.role == PRODUCT for r in roles) and basis not in {"model", "record"}:
        raise AppError("basis_not_set", "자료 폴더 검색 기준을 먼저 저장하세요.", 409)
    cache: list[shipping.BlRegistry] = []
    proto = prototype_mode()

    def reg_once() -> shipping.BlRegistry:
        if not cache:
            cache.append(bl_reg() if bl_reg else shipping.BlRegistry())
        return cache[0]

    def ship_tuple(n: int) -> tuple:
        t, problems, evidence, insp = ship[n]
        if roles[
            n
        ].manual:  # 직접 지정한 선적서류: 내용 확인 결과가 없어도(JSON 등) 같은 B/L 확인을 거친다
            return t, problems, evidence, insp or dict(_NO_INSP)
        return ship[n]

    idx = range(len(items))
    usable = [n for n in idx if not roles[n].conflict and roles[n].role != UNKNOWN]
    loose_ref = [n for n in usable if roles[n].role == PRODUCT and not in_folder[n]]
    folder_ref = [n for n in usable if roles[n].role == PRODUCT and in_folder[n]]
    loose_ship = [n for n in usable if roles[n].role == SHIP and not in_folder[n]]
    folder_ship = [n for n in usable if roles[n].role == SHIP and in_folder[n]]

    files: dict[int, _File] = {}
    for n, f in zip(
        loose_ref,
        _classify_refs(basis, [items[n] for n in loose_ref], reg) if loose_ref else [],
        strict=True,
    ):
        files[n] = f
    for n, f in zip(
        folder_ref,
        _classify_product_folder(
            basis,
            [items[n] for n in folder_ref],
            [parsed[n] for n in folder_ref],
            items,
            parsed,
            reg,
        )
        if folder_ref
        else [],
        strict=True,
    ):
        files[n] = f
    # 같이 고른 선적서류 전부(낱개 + 폴더 안)를 B/L 근거로 같이 본다(인보이스 번호·B/L 서류 이어 주기)
    pairs = [(items[n], ship_tuple(n)) for n in loose_ship] + [
        (items[n], ship_tuple(n))
        for n in folder_ship
        if ship_tuple(n)[0] not in (None, "?") or roles[n].manual
    ]
    entries = _ship_entries(pairs)
    checkable = [e for e in entries if e["insp"] is not None and e["type"] != "?"]
    if checkable:
        shipping.resolve_bls(checkable, reg_once())
    by_name = {e["key"]: e for e in entries}
    for n, f in zip(
        loose_ship,
        _classify_shipping([by_name[str(items[n]["name"])] for n in loose_ship]),
        strict=True,
    ):
        files[n] = f
    folder_pairs = [(items[n], ship_tuple(n)) for n in folder_ship]
    for n, f in zip(
        folder_ship,
        _classify_folders(folder_pairs, by_name, reg_once) if folder_pairs else [],
        strict=True,
    ):
        files[n] = f
    for n in idx:
        r = roles[n]
        if n not in files:  # 확인 필요(근거 없음·섞임) 또는 직접 지정이 내용과 반대
            key = str(items[n]["name"])
            parent = key.rsplit("/", 1)[0] if "/" in key else ""
            files[n] = _File(
                key,
                "배치 위치 확인 필요"
                if r.role == UNKNOWN
                else f"{PLACE_LABEL[r.role]}(직접 지정 재확인)",
                problems=list(r.problems),
                copy_name=_base(key),
                group="unknown"
                if r.role == UNKNOWN
                else ("shipping" if r.role == SHIP else "reference"),
                folder=parent,
            )
        f = files[n]
        f.placement = r.role
        f.placed_by = "manual" if r.manual else "auto"
        f.conflict = r.conflict
        f.place_why = "; ".join(r.why)
        if r.role in PLACE_LABEL and r.why and not r.conflict:
            f.evidence.insert(0, f"배치 위치 {PLACE_LABEL[r.role]}: {f.place_why}")
        f.bundle_key = f"{f.group}:{f.folder}" if f.folder else ""
        _owner_check(f, items[n], proto)
    out = [files[n] for n in idx]
    _mark_collisions(out)
    return out


def _classify_product_folder(
    basis: str,
    items: list[dict],
    parsed: list[dict | None],
    all_items: list[dict],
    all_parsed: list[dict | None],
    reg: Registry,
) -> list[_File]:
    """[폴더 선택]으로 고른 현품사진 쪽 파일: 모델(실적) 폴더 기준 내부 구조 그대로 → 현품사진 및 한글표시 사항 / {모델|실적} / 하위 폴더 / 파일.
    모델(실적) 폴더 = 경로 중 처음으로 아는 모델(실적번호 기준이면 12자리 실적번호) 이름인 폴더. 없으면 고른 폴더가 묶음이고
    모델은 그 묶음 JSON 내용에서 하나일 때만. 근거가 다르거나 모자라면 그 파일만 확인 필요."""
    known = _known_models(all_items, all_parsed, reg)
    batch_accepted: dict[str, set[str]] = {}
    for item, p in zip(all_items, all_parsed, strict=True):
        if (
            p
            and p["accepted"]
            and _REC_RE.fullmatch(p["record"])
            and (p["kind"] or _kind_by_name(_base(str(item["name"])))) == DECL
        ):
            batch_accepted.setdefault(p["record"], set()).add(p["accepted"].isoformat())

    def root_of(dirs: list[str]) -> int | None:
        for k, seg in enumerate(dirs):
            v = seg.strip()
            if v.upper() in known or (basis == "record" and _REC_RE.fullmatch(v)):
                return k
        return None

    rows = []
    for item in items:
        dirs = str(item["name"]).split("/")[:-1]
        k = root_of(dirs)
        bundle = "/".join(dirs[: k + 1]) if k is not None else dirs[0]
        rows.append((dirs, k, bundle))
    bundle_models: dict[str, set[str]] = {}
    bundle_records: dict[str, set[str]] = {}
    for (_dirs, _k, bundle), p in zip(rows, parsed, strict=True):
        if p:
            bundle_models.setdefault(bundle, set()).update(p["models"])
            if _REC_RE.fullmatch(p["record"]):
                bundle_records.setdefault(bundle, set()).add(p["record"])

    out: list[_File] = []
    for item, p, (dirs, k, bundle) in zip(items, parsed, rows, strict=True):
        key = str(item["name"])
        name = _base(key)
        stem, _, ext = name.rpartition(".")
        ext = ext.lower()
        sub = tuple(dirs[k + 1 :] if k is not None else dirs[1:])
        root_name = dirs[k].strip() if k is not None else ""
        problems: list[str] = []
        evidence: list[str] = []
        kinds = {
            t for t, _ in (shipping.cached(str(item.get("sha256") or "")) or {}).get("content", [])
        }
        if p:
            kind = p["kind"] or _kind_by_name(name) or DECL
        elif kinds & set(_PRODUCT_CONTENT):
            kind = _PRODUCT_CONTENT[sorted(kinds & set(_PRODUCT_CONTENT))[0]]
        elif ext in shipping.EXCEL_EXT:
            kind = EXCEL
        else:
            kind = REF
        is_json = ext == "json"
        f = _File(key, kind, copy_name=name, folder=bundle, sub=sub)
        if is_json and p is None:
            problems.append("JSON 내용을 읽지 못함 - 파일을 확인하세요")
        elif is_json and p and not p["has_receipt"]:
            problems.append("지원하지 않는 JSON 형식: 실적번호 칸 receipt_no가 없음")
        if not all(_segment(x) for x in (name, *sub)):
            problems.append("파일·폴더 이름을 확인하세요")

        # 모델: 담당자 지정 > JSON 내용 > 모델 폴더 이름 > 같은 묶음 JSON(하나일 때) > 파일 이름의 아는 모델
        content_models = p["models"] if p else []
        picked_models = _models_of([m for m in (item.get("models") or []) if isinstance(m, str)])
        root_model = root_name.upper() if root_name and root_name.upper() in known else ""
        if picked_models:
            extra = [m for m in picked_models if content_models and m not in content_models]
            if extra:
                problems.append(
                    f"지정한 모델 {', '.join(extra)}이(가) JSON 내용({', '.join(content_models)})에 없음"
                )
            else:
                f.models, note = picked_models, "담당자 지정"
                evidence.append(f"모델 {', '.join(f.models)}: {note}")
        elif content_models:
            f.models = content_models
            evidence.append(f"모델 {', '.join(f.models)}: JSON 내용")
            if root_model and root_model not in content_models:
                problems.append(
                    f"모델 근거가 서로 다름: {', '.join(content_models)}(JSON 내용), {root_model}(폴더 이름)"
                )
        elif root_model:
            f.models = [root_model]
            evidence.append(f"모델 {root_model}: 폴더 이름(아는 모델)")
        elif len(bundle_models.get(bundle, set())) == 1:
            f.models = sorted(bundle_models[bundle])
            evidence.append(f"모델 {f.models[0]}: 같은 폴더의 JSON 내용")
        else:
            names = _names_models(stem or name, known)
            if len(names) == 1:
                f.models = names
                evidence.append(f"모델 {names[0]}: 파일 이름(아는 모델)")
            elif names:
                problems.append(
                    f"파일 이름에 모델이 여러 개({', '.join(names)}) - 모델을 지정하세요"
                )

        # 실적번호: 담당자 지정 > JSON 내용 · 정밀실적 폴더 이름 · 실적 폴더 이름(서로 같아야) > 묶음 JSON > 등록 정보
        rec_folder = next((rf for rf in (record_folder(x) for x in sub) if rf), None)
        sources: list[tuple[str, str]] = []
        if p and _REC_RE.fullmatch(p["record"]):
            sources.append((p["record"], "JSON 내용"))
        elif p and p["record"]:
            problems.append(f"JSON 실적번호가 12자리가 아님({p['record']})")
        if rec_folder:
            sources.append((rec_folder[0], "정밀실적 폴더 이름"))
        if basis == "record" and k is not None and _REC_RE.fullmatch(root_name):
            sources.append((root_name, "실적 폴더 이름"))
        picked = str(item.get("record") or "").strip()
        rec_note = ""
        if picked:
            content = [v for v, _ in sources]
            if not _REC_RE.fullmatch(picked):
                problems.append("지정한 실적번호가 12자리가 아님")
            elif content and any(v != picked for v in content):
                problems.append(
                    f"지정한 실적번호가 원본({', '.join(sorted(set(content)))})과 다름 - 파일을 확인하세요"
                )
            else:
                f.record, rec_note = picked, "담당자 지정"
        else:
            f.record, rec_note = _one(sources, "실적번호", problems)
        if not f.record and not picked and basis == "record":
            recs = bundle_records.get(bundle, set())
            where = "같은 폴더의 JSON"
            if not recs and len(f.models) == 1:
                recs, where = reg.model_records.get(f.models[0], set()), "등록 정보(모델 → 실적)"
            if len(recs) == 1:
                f.record, rec_note = next(iter(recs)), where
            elif len(recs) > 1:
                problems.append(
                    f"실적이 여러 개({', '.join(sorted(recs))}) - 실적번호를 지정하세요"
                )
        if f.record:
            evidence.append(f"실적번호 {f.record}: {rec_note}")
            f.other_owner = f.record in reg.other_records  # 막을지·경고할지는 _owner_check

        # 승인일(시험성적서): 원본 approval_date · 정밀실적 폴더 날짜 · 같이 고른 수입신고서 · 등록된 실적 승인일 — 다르면 확인 필요
        if kind == REPORT and f.record:
            days: list[tuple[str, str]] = []
            if p and p["approval"]:
                days.append((p["approval"].isoformat(), "시험성적서 approval_date"))
            if rec_folder and rec_folder[1]:
                days.append((rec_folder[1], "정밀실적 폴더 날짜"))
            days += [
                (d, "같이 고른 수입신고서 accepted_date")
                for d in sorted(batch_accepted.get(f.record, set()))
            ]
            if reg.record_dates.get(f.record):
                days.append((reg.record_dates[f.record], "등록된 실적 승인일"))
            if len({v for v, _ in days}) > 1:
                problems.append(
                    "승인일 확인 필요: 원본 날짜가 서로 다름("
                    + ", ".join(f"{v} {w}" for v, w in days)
                    + ")"
                )
            elif days:
                f.approved = days[0][0]
                evidence.append(f"승인일 {f.approved}: {' · '.join(w for _, w in days)}")
        for m in f.models:
            if not _segment(m):
                problems.append(f"모델명에 폴더에 쓸 수 없는 글자가 있음({m})")

        # 사본 이름: 원래 이름(구조 보존). 단 JSON 이름에 서류 종류가 없으면 자료 찾기(a3)가 찾도록 '{실적번호} {종류}.json'
        if is_json and f.record and kind in (DECL, REPORT) and kind not in re.sub(r"\s", "", name):
            f.copy_name = f"{f.record} {kind}.json"
            evidence.append(f"사본 이름 {f.copy_name}: 자료 찾기가 서류 종류를 이름으로 찾음")
        f.evidence = evidence
        f.problems = problems
        if problems:
            out.append(f)
            continue
        if basis == "record":
            if not f.record:
                problems.append("소속을 알 수 없음(실적번호 근거 없음) - 실적번호를 지정하세요")
            else:
                f.targets = [(MODEL_DOCS_DIR, f.record, *sub)]
        elif not f.models:
            problems.append("소속을 알 수 없음(모델 근거 없음) - 모델을 지정하세요")
        elif kind == REPORT and not rec_folder:
            if not f.record:
                problems.append("실적번호 확인 필요 - 지정하세요")
            elif not f.approved:
                problems.append("승인일 확인 필요: 원본에 날짜가 없음")
            else:
                folder = precise_dir(f.record, date.fromisoformat(f.approved))
                f.targets = [(MODEL_DOCS_DIR, m, *sub, folder) for m in f.models]
        else:
            f.targets = [(MODEL_DOCS_DIR, m, *sub) for m in f.models]
        out.append(f)
    return out


def _ship_entries(pairs: list[tuple[dict, tuple]]) -> list[dict]:
    """선적서류(또는 확인 필요) 파일 → B/L 판단용 항목. name = 파일 이름(경로 뺌), key = 고른 이름(폴더 경로 포함)."""
    entries = []
    for item, (t, problems, evidence, insp) in pairs:
        key = str(item["name"])
        name = _base(key)
        if not _segment(name):
            problems = [*problems, "파일 이름을 확인하세요"]
        entries.append(
            {
                "key": key,
                "name": name,
                "type": t,
                "insp": insp,
                "picked": item.get("bl") or "",
                "problems": list(problems),
                "evidence": list(evidence),
            }
        )
    return entries


def _classify_shipping(entries: list[dict]) -> Iterator[_File]:
    """낱개 선적서류 파일: 종류(내용) + B/L(내용·같이 고른 서류·등록 정보·담당자 지정) → 화주 폴더 / 선적서류 / {B/L}.
    실제 B/L 폴더(재사용·새 폴더)는 미리보기(plan)에서 Drive를 보고 정한다. 여기 targets는 B/L 단위 자리표시."""
    for e in entries:
        f = _File(
            e["key"],
            shipping.kind_label(e["type"]) if e["type"] != "?" else "선적서류 확인 필요",
            evidence=e["evidence"],
            problems=e["problems"],
            copy_name=e["name"],
            group="shipping",
            bl=e.get("bl", ""),
            bl_options=e.get("bl_options", []),
        )
        if not f.problems and f.bl:
            f.targets = [(shipping.SHIP_DIR, f.bl)]
        elif not f.problems:
            f.problems.append("B/L을 찾지 못함 - B/L을 고르거나 입력하세요")
        yield f


def bundle_roots(
    names: list[str],
    bl_of: dict[str, set[str]],
    docs: set[str] | None = None,
    unread: set[str] | None = None,
) -> tuple[dict[str, str], set[str]]:
    """[폴더 선택] 파일 경로('고른폴더/…/파일') → B/L 폴더 묶음(선적 건) 경로. 순수 함수. 깊이와 상관없이 나눈다(12/11 보완).
    폴더마다 하위 폴더를 셋으로 본다: 선적서류 폴더(docs — 내용·이름으로 선적서류 종류가 정해진 파일이 있음),
    판독 못 한 폴더(unread — 내용을 확인하지 못한 파일만), 딸린 폴더(사진·JSON 등 선적서류가 아닌 파일만).
    - 폴더에 파일이 바로 있으면 그 폴더가 선적 건 1개(하위 폴더는 내부 구조 그대로).
    - 선적서류 폴더가 하나뿐이면: 딸린 폴더(사진 등)가 있으면 이 폴더가 선적 건(사진 폴더는 내부 구조), 단 그 하위 폴더가
      다시 여러 건으로 나뉘면 그 건들을 쓴다. 다른 하위 폴더가 없으면 그 폴더 안으로 내려가 본다('화주/선적서류/…'를 고름).
    - 선적서류·판독 못 한 폴더가 둘 이상이면 하위 폴더마다 나눈다(서로 다른 건을 한 B/L 폴더에 합치지 않음, 판독 못 한 폴더는
      따로 보류돼 다른 건을 막지 않음). 단 모두 선적서류 폴더이고 모두 같은 B/L 하나로 읽히면 한 건으로 둔다.
    bl_of: 파일 경로 → 내용·등록 근거 B/L 후보. 두 번째 값(애매한 묶음)은 지금 쓰지 않아 늘 비어 있다(호환용)."""
    docs = docs or set()
    unread = unread or set()

    def walk(prefix: tuple[str, ...], files: list[list[str]]) -> dict[str, str]:
        d = len(prefix)
        here = "/".join(prefix)
        whole = {"/".join(p): here for p in files}
        if any(len(p) == d + 1 for p in files):
            return whole
        kids: dict[str, list[list[str]]] = {}
        for p in files:
            kids.setdefault(p[d], []).append(p)

        def role(k: str) -> str:
            keys = ["/".join(p) for p in kids[k]]
            if any(x in docs or bl_of.get(x) for x in keys):
                return "docs"
            return "unread" if any(x in unread for x in keys) else "attach"

        roles = {k: role(k) for k in kids}
        main = [k for k, r in roles.items() if r != "attach"]
        if not main:
            return whole
        if len(main) == 1:
            sub = walk((*prefix, main[0]), kids[main[0]])
            if len(kids) == 1:
                return sub
            if len(set(sub.values())) <= 1:
                return whole  # 선적 건 1개 + 사진 등 딸린 폴더 → 이 폴더가 선적 건
            out = dict(sub)
            for k in kids:
                if k != main[0]:
                    out.update({"/".join(p): "/".join((*prefix, k)) for p in kids[k]})
            return out
        bls = {k: set().union(*(bl_of.get("/".join(p), set()) for p in kids[k])) for k in main}
        same = {frozenset(v) for v in bls.values()}
        if all(roles[k] == "docs" for k in main) and len(same) == 1 and len(next(iter(same))) == 1:
            return whole  # 하위 폴더가 모두 같은 B/L 하나 → 한 건(예: CI 폴더·B/L 폴더로 나눠 둠)
        out = {}
        for k in kids:
            if roles[k] == "attach":
                out.update({"/".join(p): "/".join((*prefix, k)) for p in kids[k]})
            else:
                out.update(walk((*prefix, k), kids[k]))
        return out

    tops: dict[str, list[list[str]]] = {}
    for n in names:
        parts = n.split("/")
        tops.setdefault(parts[0], []).append(parts)
    result: dict[str, str] = {}
    for top, files in tops.items():
        result.update(walk((top,), files))
    return result, set()


def _classify_folders(
    pairs: list[tuple[dict, tuple]],
    entries: dict[str, dict],
    reg: Callable[[], shipping.BlRegistry],
) -> Iterator[_File]:
    """[폴더 선택] 파일들: B/L 폴더 묶음마다 B/L을 정하고(묶음 안 선적서류 내용·등록 정보, 담당자 지정), 묶음 안 모든 파일을
    화주 폴더 / 선적서류 / {B/L 폴더} / 하위 폴더 / 파일 로 둔다. 정하지 못하면 그 묶음 전체 확인 필요."""
    names = [str(i["name"]) for i, _ in pairs]
    bl_of = {k: set((e.get("cands") or {}).keys()) for k, e in entries.items() if "/" in k}
    docs = {k for k, e in entries.items() if "/" in k and e.get("type") not in (None, "?")}
    unread = {str(i["name"]) for i, s in pairs if s[0] == "?"}
    roots, mixed = bundle_roots(names, bl_of, docs, unread)
    bundles: dict[str, list[tuple[dict, tuple]]] = {}
    for item, s in pairs:
        bundles.setdefault(roots[str(item["name"])], []).append((item, s))
    decided: dict[str, tuple[str, list[str], list[str], list[str]]] = {}
    for root, members in bundles.items():
        picked = next((str(i.get("bl") or "") for i, _ in members if i.get("bl")), "")
        unread = [str(i["name"]) for i, s in members if s[0] == "?"]
        docs = [entries[str(i["name"])] for i, s in members if str(i["name"]) in entries]
        bl, options, problems, evidence = shipping.bundle_bl(
            root.rsplit("/", 1)[-1], docs, picked, reg()
        )
        if unread and not bl:
            problems = [
                *problems,
                f"내용을 확인하지 못한 파일 {len(unread)}개 - 폴더를 다시 고르세요",
            ]
        if root in mixed and bl and not picked:
            problems = [
                *problems,
                f"하위 폴더 중 선적서류가 없는 폴더가 있어 모두 같은 B/L({bl})인지 모름 - 확인 뒤 B/L을 지정하세요",
            ]
            bl = ""
        decided[root] = (bl, options, problems, evidence)
    for item, (t, problems, evidence, _insp) in pairs:
        key = str(item["name"])
        root = roots[key]
        bl, options, b_problems, b_evidence = decided[root]
        rest = key[len(root) + 1 :].split("/")
        name, sub = rest[-1], tuple(rest[:-1])
        kind = (
            shipping.kind_label(t)
            if t not in (None, "?")
            else "B/L 폴더 안 자료" + (" (JSON)" if name.lower().endswith(".json") else "")
        )
        f = _File(
            key,
            kind,
            evidence=[*b_evidence, *(evidence if t not in (None, "?") else [])],
            problems=list(b_problems),
            copy_name=name,
            group="shipping",
            bl=bl,
            bl_options=options,
            folder=root,
            sub=sub,
        )
        if t not in (None, "?") and problems:  # 서류 종류 의견은 묶음 배치를 막지 않고 근거로만
            f.evidence.append("참고: " + " / ".join(problems))
        if not all(_segment(x) for x in (name, *sub)):
            f.problems.append("파일·폴더 이름을 확인하세요")
        if not f.problems and f.bl:
            f.targets = [(shipping.SHIP_DIR, f.bl, *sub)]
        elif not f.problems:
            f.problems.append("B/L을 찾지 못함 - B/L을 고르거나 입력하세요")
        yield f


def _classify_refs(basis: str, items: list[dict], reg: Registry) -> list[_File]:
    """참고자료(수입신고서·시험성적서 JSON, 엑셀, 자료)만. 선적서류는 근거에 넣지 않는다(CI.xlsx를 모델명으로 보지 않게)."""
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
    return [
        _classify_one(basis, i, p, reg, known, batch_records, batch_accepted)
        for i, p in zip(items, parsed, strict=True)
    ]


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
    f.other_owner = bool(f.record) and f.record in reg.other_records  # _owner_check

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


def _view(f: _File, paths: list[str], new: list[bool] | None = None) -> dict:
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
        "group": f.group,
        "bl": f.bl,
        "bl_options": f.bl_options,
        "folder": f.folder,
        "bl_folder": f.bl_folder,
        "bl_folder_new": f.bl_folder_new,
        "place_note": f.place_note,
        "placement": f.placement,
        "placed_by": f.placed_by,
        "place_why": f.place_why,
        "conflict": f.conflict,
        "bundle_key": f.bundle_key,
        "other_owner": f.other_owner,  # 다른 화주에 등록된 실적번호(12/11)
        "owner_warned": f.owner_warned,  # 프로토타입 모드: 담당자 확인으로 경고만
        "owner_confirmable": f.owner_confirmable,  # 화면에 '확인함' 체크를 보일지(프로토타입 모드·아직 확인 전)
        "targets": [
            {
                "path": path,
                "bundle": f.bl_folder or (t[1] if len(t) > 1 else t[0]),
                "status": "planned",
                "reason": "",
                "new_folder": bool(new[i]) if new else False,
            }
            for i, (path, t) in enumerate(zip(paths, f.targets, strict=True))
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
    files = classify(basis, items, registry(shipper_id), lambda: _bl_registry(shipper_id))
    for f in files:  # 자동 분류 단계(Drive 안 봄): B/L 폴더 묶음 표시만
        if f.group == "shipping" and f.targets:
            f.bl_folder = "/".join((shipping.SHIP_DIR, f.bl))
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
            elif data:
                # 받은 내용으로 다시 확인(미리보기 때와 다르면 경로가 바뀌어 key가 맞지 않음 → 저장 안 함)
                i["sha256"] = shipping.inspect_bytes(_base(i["name"]), data)["sha256"]
    files = classify(basis, items, registry(shipper_id), lambda: _bl_registry(shipper_id))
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
            new: dict[str, list[bool]] = {}
            ship_files = [f for f in files if f.group == "shipping" and f.targets]
            places = _ship_places(root, ship_files, items, headers) if ship_files else {}
            for f in files:
                try:
                    if f.group == "shipping" and f.targets:
                        place = places[f.bl]
                        if isinstance(place, AppError):
                            raise place
                        parts = (*place.parts, *f.sub)
                        f.targets = [parts]
                        f.bl_folder = "/".join((label, *place.parts))
                        f.bl_folder_new = place.new
                        f.place_note = place.note
                        if place.note:
                            f.evidence.append(f"B/L 폴더: {place.note}")
                        if place.parent_id and f.sub:
                            got = _path(place.parent_id, f.sub, headers)
                            located[f.name] = [(got[0], parts)]
                            new[f.name] = [got[0] is None]
                        else:
                            located[f.name] = [(place.parent_id, parts)]
                            new[f.name] = [place.parent_id is None]
                    else:
                        located[f.name] = [_path(root, t, headers) for t in f.targets]
                        new[f.name] = [p is None for p, _ in located[f.name]]
                except AppError as e:  # 기존 정밀실적 폴더 날짜 다름·같은 B/L 폴더 여러 개 등: 그 파일만 확인 필요
                    f.problems.append(e.message)
                    f.targets = []
            _mark_collisions(files)  # 실제 자리(재사용 폴더 이름 포함)로 한 번 더
            views = [
                _view(
                    f,
                    ["/".join((label, *parts, f.copy_name)) for _, parts in located.get(f.name, [])]
                    if not f.problems
                    else [],
                    new.get(f.name) if not f.problems else None,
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


MAX_CONTENT_SCAN = (
    40  # 이름이 임의인 기존 B/L 폴더를 내용으로 찾을 때 여는 폴더 수 상한(드라이브 조회 수 제한)
)


def _ship_places(
    root: str, files: list[_File], items: list[dict], headers: dict[str, str]
) -> dict[str, "shipping.Place | AppError"]:
    """B/L마다 실제 B/L 폴더 자리(읽기만). 화주 폴더 바로 아래·선적서류 안·처리완료 안을 한 번씩 읽는다.
    이름으로 못 찾은 B/L은 선적서류 안 이름이 임의인 폴더(어느 B/L과도 이름이 맞지 않는 것, MAX_CONTENT_SCAN개까지)를 열어
    같은 내용(sha256) 파일이 있는지 본다. 새 폴더 이름: 고른 폴더 이름에 그 B/L이 있으면 그 이름, 아니면 B/L 번호."""
    kids = _children(root, headers)
    done: list[dict] = []
    for c in kids:
        if c.get("mimeType") == drive.FOLDER_MIME and folders.top_area(c) == folders.DONE:
            done.extend(_children(c["id"], headers))
    ship_dirs = shipping.ship_dirs(kids, drive.FOLDER_MIME)
    ship_kids = _children(ship_dirs[0]["id"], headers) if len(ship_dirs) == 1 else None
    bls = sorted({f.bl for f in files})
    named = {
        str(c["id"])
        for c in ship_kids or []
        for bl in bls
        if c.get("mimeType") == drive.FOLDER_MIME and shipping.bl_match(str(c["name"]), bl)
    }
    shas: dict[str, set[str]] = {}
    for f in files:
        item = next((i for i in items if str(i["name"]) == f.name), {})
        sha = str(item.get("sha256") or "")
        if not sha and item.get("text"):
            sha = hashlib.sha256(str(item["text"]).encode("utf-8")).hexdigest()
        if sha:
            shas.setdefault(f.bl, set()).add(sha)
    opened: dict[str, set[str]] = {}

    def content_hits(bl: str) -> list[dict]:
        want = shas.get(bl, set())
        if not want or ship_kids is None:
            return []
        hits = []
        others = [
            c
            for c in ship_kids
            if c.get("mimeType") == drive.FOLDER_MIME and str(c["id"]) not in named
        ][:MAX_CONTENT_SCAN]
        for c in others:
            cid = str(c["id"])
            if cid not in opened:
                opened[cid] = {str(x.get("sha256Checksum") or "") for x in _children(cid, headers)}
            if opened[cid] & want:
                hits.append(c)
        return hits

    out: dict[str, shipping.Place | AppError] = {}
    for bl in bls:
        folder_names = sorted(
            {
                f.folder.rsplit("/", 1)[-1]
                for f in files
                if f.bl == bl and f.folder and shipping.bl_match(f.folder.rsplit("/", 1)[-1], bl)
            }
        )
        has_name = any(
            c.get("mimeType") == drive.FOLDER_MIME and shipping.bl_match(str(c["name"]), bl)
            for c in [*(ship_kids or []), *kids]
        )
        try:
            out[bl] = shipping.locate(
                bl,
                kids,
                ship_kids,
                done,
                folders.top_area,
                drive.FOLDER_MIME,
                new_name=folder_names[0] if len(folder_names) == 1 else "",
                same_content=[] if has_name else content_hits(bl),
            )
        except AppError as e:
            out[bl] = e
    return out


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
                folder = parent
                if not hit and not parent:
                    # 미리보기 때 없던 폴더: 만들거나(이미 생겼으면 그 폴더) 그 안을 다시 본다 — 재시도·같은 묶음의 앞 파일이
                    # 만든 폴더에 같은 파일이 이미 있으면 다시 올리지 않는다
                    folder, _ = _path(root, parts, headers, create=True)
                    hit = _find(folder, f.copy_name, headers, directory=False) if folder else None
                if hit and hit.get("sha256Checksum") == hashlib.sha256(data).hexdigest():
                    target.update(status=ALREADY, reason="")
                elif hit:
                    target.update(status=FAILED, reason=CONFLICT_REASON)
                elif not folder:
                    raise AppError(
                        "folder_not_confirmed", "생성한 폴더를 확인하지 못했습니다.", 502
                    )
                else:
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
