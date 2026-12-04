"""드라이브 '검역 이력 공유본' 시트 → 실적(실적접수번호·승인일). google-test 브랜치 전용(PR 안 함, LSY 12/04).

서류접수 폴더(DRIVE_INBOX_FOLDER_ID) 맨 위에 있는 구글 시트. '실적접수번호 (승인일)' 칸(V열)에
'{실적접수번호} (20XX.XX.XX)'로 적혀 있다(체크용). 시트 순서: 1번째 = A사, 3번째 = B사(LSY 확인 12/04).
- 검증용 파일이라 두 칸만 읽는다: 실적번호·승인일(V열) + 한글 제품명(모델넘버)(L열, 모델 매칭용).
  재질·제조사 등 다른 칸은 쓰지 않는다(LSY 12/04).
- 이미 있는 실적의 승인일은 덮지 않는다. 새로 만든 실적은 메모에 "확인 필요".
- 읽기만 한다(드라이브 쓰기·이동 없음).
"""

import io
import re

from openpyxl import load_workbook

from app.a3_judge.history_lookup.model_key import model_from_name
from app.core.schema.fields import Evidence
from app.core.schema.history import C_NAME_EN, C_NAME_KO
from app.core.schema.record import Record
from app.core.storage import drive
from app.core.storage import work_db_more as store

SHEET_INDEX = {"A": 0, "B": 2}  # 화주 → 시트 순서(0부터)
NAME_RE = re.compile(r"검역\s*이력.*공유")
# 날짜가 없거나('202300233982'만) 줄바꿈·공백이 끼어도 번호는 읽는다(12/04)
CELL_RE = re.compile(r"(\d{12})(?:\D{0,5}?(\d{4})[.\-/](\d{1,2})[.\-/](\d{1,2}))?")


def model_key(model: str) -> str:
    """모델 비교용: 대문자, 영문·숫자만('AB-100' = 'AB 100' = 'ab100')."""
    return re.sub(r"[^0-9A-Z]", "", (model or "").upper())


REF = "drive-sheet:검역이력공유본"


def _sheet_in(folder_id: str, h: dict[str, str]) -> dict | None:
    for k in drive.list_children(folder_id, h):
        if k.get("mimeType") == drive.SHEET_MIME and NAME_RE.search(str(k.get("name", ""))):
            return k
    return None


def find_sheet(root_id: str, h: dict[str, str]) -> dict | None:
    """'검역 이력 (공유본)' 시트 찾기: ① 서류접수 폴더 안 → ② 그 위 폴더(서류 접수와 나란히 있음, LSY 12/04)
    → ③ 드라이브 전체에서 이름으로."""
    got = _sheet_in(root_id, h)
    if got:
        return got
    try:
        r = drive.google_request(
            "GET",
            f"{drive.API}/{root_id}",
            params={"fields": "parents", "supportsAllDrives": "true"},
            headers=h,
            timeout=30,
        )
        r.raise_for_status()
        for parent in r.json().get("parents", []):
            got = _sheet_in(parent, h)
            if got:
                return got
        r = drive.google_request(
            "GET",
            drive.API,
            params={
                "q": f"name contains '검역' and mimeType = '{drive.SHEET_MIME}' and trashed = false",
                "fields": "files(id,name,mimeType)",
                "pageSize": 50,
                "supportsAllDrives": "true",
                "includeItemsFromAllDrives": "true",
            },
            headers=h,
            timeout=30,
        )
        r.raise_for_status()
        for k in r.json().get("files", []):
            if NAME_RE.search(str(k.get("name", ""))):
                return k
    except Exception:  # noqa: BLE001 — 못 찾으면 '시트 없음'으로
        return None
    return None


def _norm(s: object) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def parse_rows(data: bytes, shipper_id: str) -> list[dict]:
    """시트 → [{record_no, approved_on, model}]. 실적번호(V열)·한글 제품명(L열)만 읽는다."""
    idx = SHEET_INDEX.get(shipper_id)
    if idx is None:
        return []
    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    if idx >= len(wb.worksheets):
        return []
    rows = list(wb.worksheets[idx].iter_rows(values_only=True))
    head_i, col, name_col, en_col = -1, 21, 11, 23  # 머리글을 못 찾으면 V열·L열·X열
    for i, r in enumerate(rows[:15]):
        names = [_norm(v) for v in r]
        hit = [j for j, n in enumerate(names) if n.startswith("실적접수번호")]
        if hit:
            head_i, col = i, hit[0]
            nm = [
                j
                for j, n in enumerate(names)
                if n == _norm(C_NAME_KO) or n.startswith("한글제품명")
            ]
            name_col = nm[0] if nm else name_col
            en = [
                j
                for j, n in enumerate(names)
                if n == _norm(C_NAME_EN) or n.startswith("영문제품명")
            ]
            en_col = en[0] if en else en_col
            break

    def cell(r: tuple, j: int) -> str:
        return str(r[j]) if j < len(r) and r[j] is not None else ""

    out = []
    for r in rows[head_i + 1 :]:
        raw = cell(r, col).strip()
        # '전기밥솥(모델) 부분품'도 같은 모델(본품 실적). 괄호 안 쉼표 뒤는 뺀다
        model = model_from_name(cell(r, name_col)).split(",")[0].strip().upper()
        if not model_key(model):
            model = ""  # '전기밥솥부속품(내솥)'처럼 괄호 안이 모델 코드가 아니면 모델 없음 → 영문 제품명으로(12/04)
        name_en = cell(r, en_col).strip()
        base = {"model": model, "name_en": name_en, "raw": raw}
        m = CELL_RE.search(raw)
        if not m:
            if (model or name_en) and raw:
                out.append({"record_no": "", "approved_on": "", **base})
            continue
        day = f"{m.group(2)}-{int(m.group(3)):02d}-{int(m.group(4)):02d}" if m.group(2) else ""
        out.append({"record_no": m.group(1), "approved_on": day, **base})
    return out


def register(shipper_id: str, items: list[dict]) -> list[str]:
    """실적번호·승인일만 등록. 있는 승인일은 덮지 않는다. 돌려주는 값: 등록·갱신한 실적번호."""
    saved = []
    for it in items:
        no = it["record_no"]
        if not no:
            continue
        got = store.get_record(no)
        rec = got[0] if got else Record(record_no=no)
        rec.approved_on = rec.approved_on or it["approved_on"]
        if it.get("model") and it["model"] not in rec.products:
            rec.products.append(it["model"])
        if all(e.ref != REF for e in rec.evidence):
            rec.evidence.append(
                Evidence(
                    source="HISTORY",
                    ref=REF,
                    note="드라이브 검역 이력 공유본 '실적접수번호 (승인일)' 칸",
                )
            )
            if not got:
                rec.memo = "검역 이력 공유본(검증용)에서 번호·승인일·모델만 가져옴 - 확인 필요"
        store.save_record(rec, shipper_id)
        saved.append(no)
    return saved


def _raw_path(shipper_id: str):
    from app.core.config import get_settings

    return get_settings().data_path / "registry" / f"sheet_raw_{shipper_id}.json"


def name_key(name_en: str) -> str:
    """영문 제품명 비교용('INNER POT' = 'Inner-Pot')."""
    return "EN:" + model_key(name_en) if model_key(name_en) else ""


def _save_raw(shipper_id: str, items: list[dict]) -> None:
    """확인용(내 PC만): 모델(또는 'EN:영문명') → {raw: V열 원래 글자들, nos: 실적번호들}.
    모델 코드 없는 줄(내솥 등)은 영문 제품명(X열)으로 묶는다(12/04)."""
    import json

    by: dict[str, dict[str, list[str]]] = {}
    for it in items:
        k = model_key(it.get("model", "")) or name_key(it.get("name_en", ""))
        if not k:
            continue
        d = by.setdefault(k, {"raw": [], "nos": []})
        if it.get("raw") and it["raw"] not in d["raw"]:
            d["raw"].append(it["raw"])
        if it.get("record_no") and it["record_no"] not in d["nos"]:
            d["nos"].append(it["record_no"])
    p = _raw_path(shipper_id)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(by, ensure_ascii=False), encoding="utf-8")


def sheet_raw(shipper_id: str) -> dict[str, dict[str, list[str]]]:
    import json

    p = _raw_path(shipper_id)
    try:
        got = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except ValueError:
        return {}
    return {k: v for k, v in got.items() if isinstance(v, dict)}  # 예전 모양은 버림


def import_sheet(
    shipper_id: str, root_id: str, h: dict[str, str], skip_models: set[str] | None = None
) -> tuple[list[str], str]:
    """(등록한 실적번호, 안내 문구). 시트가 없거나 못 읽어도 예외 없이 이유만.
    skip_models: 이미 폴더(정밀 실적 폴더·정밀 신고서·성적서)로 실적을 찾은 모델 → 시트에서 안 가져옴(순서 1→2, 12/04)."""
    f = find_sheet(root_id, h)
    if not f:
        return [], "'검역 이력 (공유본)' 시트를 찾지 못함(서류 접수 폴더·그 위 폴더·이름 검색)"
    try:
        d = drive.download_doc(f)
        items = parse_rows(d[1], shipper_id) if d else []
    except Exception:  # noqa: BLE001
        return [], "검역 이력 공유본을 읽지 못함"
    _save_raw(shipper_id, items)
    skip = {model_key(m) for m in skip_models or set()}
    use = [it for it in items if not (it.get("model") and model_key(it["model"]) in skip)]
    msg = f"검역 이력 공유본 {len(items)}줄 중 폴더에 실적 없는 {len(use)}줄"
    return register(shipper_id, use), msg


def purge(shipper_id: str) -> int:
    """시트 연결을 끈 뒤 남은 공유본 자료 걷어내기(LSY 12/04).
    공유본에서만 온 실적은 지우고, 폴더·서류 근거도 있는 실적은 공유본 근거만 뺀다. 돌려주는 값: 지운 실적 수."""
    from app.core.storage.local_db import transaction

    removed = 0
    for rec, sid in store.list_records(shipper_id):
        if all(e.ref != REF for e in rec.evidence):
            continue
        rest = [e for e in rec.evidence if e.ref != REF]
        if rest:
            rec.evidence = rest
            if rec.memo.startswith("검역 이력 공유본"):
                rec.memo = ""
            store.save_record(rec, sid)
        else:
            with transaction() as conn:
                conn.execute("delete from records where record_no = ?", (rec.record_no,))
            removed += 1
    return removed
