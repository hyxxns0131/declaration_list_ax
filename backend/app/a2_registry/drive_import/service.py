"""드라이브 '현품 사진 및 라벨' 폴더의 수입신고서 JSON·시험성적서 → 등록(products·records). google-test 브랜치 전용(PR 안 함, LSY 12/04).

위치: 서류 접수(DRIVE_INBOX_FOLDER_ID) / {화주 폴더} / 현품 사진 및 라벨 / {모델명 또는 실적접수번호} / ...
- A사: 모델명 폴더마다 수입신고서.json. B사: 실적접수번호 폴더마다 수입신고서.json + 시험성적서.
- 드라이브는 읽기만(쓰기·이동·삭제 없음). 기존 기능 2 판독·등록 함수(create_upload·commit_upload)를 그대로 쓴다.
- 이미 가져온 파일(드라이브 파일 id + 수정 시각)은 DATA_DIR/registry_drive_import.json에 적어 두고 다시 넣지 않는다.
- 파일 이름·값은 로그에 찍지 않는다(개수만).
- 12/04 A사: 수입신고서는 '서류'지만 모델 폴더 안에 빈 폴더 '정밀 실적 {실적접수번호}{날짜}'가 있다 →
  폴더 이름에서 실적번호·날짜를 읽어 실적으로 등록(재질·제조업소는 같은 모델 폴더 수입신고서 기준, 확인 필요).
  날짜가 이름에 없으면 수입식품정보마루 상세의 신고필증발급일자로 채운다(mfds_detail, 실패하면 확인 필요).
"""

import json
import logging
import re

from app.a2_registry.drive_import import history_sheet, mfds_detail, progress, shipping_decl
from app.a2_registry.products.service import latest_for_model, products_for
from app.a2_registry.records import service as records
from app.a2_registry.upload.service import commit_upload, create_upload
from app.a3_judge.model_docs.service import shipper_folder_names
from app.core.config import get_settings
from app.core.schema.fields import Evidence
from app.core.schema.record import Record
from app.core.storage import drive, google_auth
from app.core.storage import work_db_more as store

log = logging.getLogger(__name__)

DOCS_DIRS = ["현품 사진 및 라벨", "현품사진 및 라벨", "현품사진 및 한글표시 사항"]
MAX_DEPTH = 6  # 연도·월 폴더가 끼어도 찾게 늘림(12/04). 원래: 화주 폴더 / 자료 폴더 / 모델(실적) 폴더 / 하위 폴더(정밀실적 등)


def _kind(name: str) -> str | None:
    n = name.replace(" ", "")
    low = n.lower()
    if low.endswith(".json"):
        if "수입신고서" in n:
            return "수입신고서"
        if "시험성적서" in n or "검사성적서" in n:
            return "시험성적서"
        return None
    if low.endswith(".pdf") and ("시험성적서" in n or "검사성적서" in n):
        return "시험성적서"
    return None


def _seen_path():
    return get_settings().data_path / "registry_drive_import.json"


def _load_seen() -> dict[str, str]:
    p = _seen_path()
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _save_seen(seen: dict[str, str]) -> None:
    _seen_path().write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")


def _find(parent: str, names: list[str], h: dict[str, str]) -> dict | None:
    kids = [k for k in drive.list_children(parent, h) if k.get("mimeType") == drive.FOLDER_MIME]
    for want in names:
        for k in kids:
            if drive.same_name(k.get("name"), want):
                return k
    return None


def _shipper_folder(shipper_id: str, root: str, h: dict[str, str]) -> tuple[dict | None, str]:
    """화주 폴더 → (폴더|None, 이유). 12/10: 기업 설정에 연결된 폴더(A4 drive_folders.pick_folder 공개 함수 —
    저장된 연결 우선, 없으면 A사 → A기업 → A, 여러 개면 고르지 않음). 화주 설정을 못 읽으면 예전처럼 'A사' 이름으로."""
    kids = drive.list_children(root, h)
    try:
        from app.a4_settings.drive_folders.service import AMBIGUOUS, CONNECTED, pick_folder

        found = pick_folder(shipper_id, kids)
    except Exception:  # noqa: BLE001 — 화주 설정을 못 읽어도 가져오기는 예전 이름으로 계속
        found = None
    if found and found[0] == CONNECTED:
        return next(k for k in kids if str(k.get("id")) == found[2]), ""
    if found and found[0] == AMBIGUOUS:
        return None, f"화주 폴더가 여러 개라 고르지 않음({found[1]})"
    if found:
        return None, "서류 접수 폴더에 이 화주 폴더가 없습니다"
    hit = _find(root, shipper_folder_names(shipper_id), h)
    return hit, "" if hit else "서류 접수 폴더에 이 화주 폴더가 없습니다"


RECORD_DIR_RE = re.compile(r"정밀\s*(?:검사)?\s*실적\D*?((?:\d[\s\-]?){11}\d)(.*)")
DATE_RE = re.compile(r"(\d{4})\s*[.\-/년]\s*(\d{1,2})\s*[.\-/월]\s*(\d{1,2})|(\d{4})(\d{2})(\d{2})")


def record_folder(name: str) -> tuple[str, str] | None:
    """'정밀 실적 202300233982 (2023.04.25)' → ('202300233982', '2023-04-25'). 날짜 없으면 ''. 아니면 None."""
    m = RECORD_DIR_RE.search(name or "")
    if not m:
        return None
    d = DATE_RE.search(m.group(2))
    if not d:
        return re.sub(r"\D", "", m.group(1)), ""
    y, mo, da = [g for g in d.groups() if g][:3]
    return re.sub(r"\D", "", m.group(1)), f"{int(y):04d}-{int(mo):02d}-{int(da):02d}"


PHOTO_EXT = (".png", ".jpg", ".jpeg", ".pdf", ".xlsx", ".xls")


def _is_photo(name: str) -> bool:
    """현품 사진·라벨 자료(12/04 LSY: 모델 폴더에 pdf·png·엑셀로 둔다). 수입신고서·성적서는 뺀다."""
    n = name.replace(" ", "")
    return n.lower().endswith(PHOTO_EXT) and not any(
        w in n for w in ("수입신고서", "시험성적서", "검사성적서", "신고필증")
    )


def _photo_path():
    return get_settings().data_path / "registry_photo_models.json"


def photo_models(shipper_id: str) -> set[str]:
    """공개: 드라이브 '현품 사진 및 라벨'에서 사진·라벨 파일이 있던 모델 폴더 이름(대문자). 마지막 가져오기 기준."""
    try:
        data = json.loads(_photo_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return set(data.get(shipper_id, []))


def _save_photo_models(shipper_id: str, models: set[str]) -> None:
    try:
        data = json.loads(_photo_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[shipper_id] = sorted(models)
    _photo_path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# 12/05 LSY: B사 사진·라벨 파일 이름에 깊이가 들어 있음 — 'STONEWARE+(MARINE+BOWL)+2.5미만.pdf'
SPEC_IN_NAME = re.compile(r"[+\s_]*(\d+(?:\.\d+)?)\s*(cm|㎝)?\s*(이상|미만)", re.I)


def spec_from_file_name(name: str) -> tuple[str, str] | None:
    """파일 이름 → (제품 이름 부분, '깊이 2.5cm 미만'). 깊이 글자가 없으면 None. 순수 함수."""
    stem = re.sub(r"\.[A-Za-z0-9]{2,5}$", "", name or "")
    m = SPEC_IN_NAME.search(stem)
    if not m:
        return None
    product = stem[: m.start()].replace("+", " ").strip(" _-")
    return product, f"깊이 {m.group(1)}cm {m.group(3)}"


def _spec_path():
    return get_settings().data_path / "registry_photo_specs.json"


def photo_specs(shipper_id: str) -> list[dict]:
    """공개: 사진·라벨 파일 이름에서 읽은 재질 구분 [{name, spec, record_no}]. 마지막 가져오기 기준."""
    try:
        return list(json.loads(_spec_path().read_text(encoding="utf-8")).get(shipper_id, []))
    except (OSError, ValueError):
        return []


def _save_photo_specs(shipper_id: str, items: list[dict]) -> None:
    try:
        data = json.loads(_spec_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    data[shipper_id] = items
    _spec_path().write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _photo_names(path: tuple[str, ...]) -> set[str]:
    """사진 파일 위 폴더 이름들 → 비교 키. 실적 폴더·12자리 숫자가 든 폴더는 실적번호로."""
    out: set[str] = set()
    for n in path:
        rec = record_folder(n)
        if rec:
            out.add(rec[0])
            continue
        out.add(n.strip().upper())
        out.update(re.findall(r"(?<!\d)\d{12}(?!\d)", n))
    return out


def _walk(
    folder_id: str,
    h: dict[str, str],
    depth: int = 0,
    parent_name: str = "",
    found: list | None = None,
    photos: set[str] | None = None,
    path: tuple[str, ...] = (),
    specs: list[dict] | None = None,
) -> list[dict]:
    """서류 파일 목록. '정밀 실적 …' 폴더는 found에 (실적번호, 날짜, 모델 폴더 이름)으로 모은다."""
    out: list[dict] = []
    for k in drive.list_children(folder_id, h):
        name = str(k.get("name", ""))
        if k.get("mimeType") == drive.FOLDER_MIME:
            rec = record_folder(name)
            if rec and found is not None:
                found.append((rec[0], rec[1], parent_name))
            if depth < MAX_DEPTH:
                out += _walk(k["id"], h, depth + 1, name, found, photos, (*path, name), specs)
        elif photos is not None and path and _is_photo(name):
            # 위 폴더 이름 모두(연도·월 폴더가 끼어도 모델 폴더가 들어가게). 실적 폴더는 실적번호만
            # (12/04 LSY: B사는 '현품 사진 및 라벨/<실적번호 폴더>/<영문 제품명>.pdf·png·xlsx')
            photos.update(_photo_names(path))
            got = spec_from_file_name(name)
            if got and specs is not None:
                nos = [n for n in _photo_names(path) if re.fullmatch(r"\d{12}", n)]
                specs.append({"name": got[0], "spec": got[1], "record_no": nos[0] if nos else ""})
            continue
        if k.get("mimeType") != drive.FOLDER_MIME and _kind(name):
            out.append(
                {
                    **k,
                    "_folder": folder_id,
                    "_folder_name": "" if record_folder(parent_name) else parent_name,
                }
            )
    return out


def register_record_folders(shipper_id: str, found: list[tuple[str, str, str]]) -> list[str]:
    """'정밀 실적' 폴더 → 실적 등록. 이미 있는 승인일은 덮지 않는다. 돌려주는 값: 등록·갱신한 실적번호."""
    saved: list[str] = []
    for record_no, day, model in found:
        got = store.get_record(record_no)
        rec = got[0] if got else Record(record_no=record_no)
        source = "폴더 이름"
        if not day and not rec.approved_on:
            day = mfds_detail.accepted_date(record_no)
            source = "수입식품정보마루 신고필증발급일자"
        if day and not rec.approved_on:
            rec.approved_on = day
        prod = latest_for_model(shipper_id, model.upper()) if model else None
        if prod:
            # 실적 재질 = 같은 모델 수입신고서 재질(이 실적을 빌려 쓴 서류 신고) — 확인 필요
            # 12/07 LSY: 자기 수입신고서가 없는 실적이면 성적서 재질이 있어도 합친다(성적서 JSON에 일부 검체만 있을 수 있음)
            own_decl = any(e.source == "IMPORT_DECL" for e in rec.evidence)
            if own_decl:
                rec.materials = rec.materials or list(prod.get("materials") or [])
            else:
                rec.materials = sorted({*rec.materials, *(prod.get("materials") or [])})
            rec.factory_code = rec.factory_code or prod.get("maker_code") or ""
            rec.factory_name = rec.factory_name or prod.get("maker_name") or ""
            rec.factory_address = rec.factory_address or prod.get("maker_address") or ""
        if model and model.upper() not in rec.products:
            rec.products.append(model.upper())
        ref = f"drive-folder:{record_no}"
        if all(e.ref != ref for e in rec.evidence):
            note = f"드라이브 '정밀 실적' 폴더({model}), 승인일 출처: {source}"
            rec.evidence.append(Evidence(source="RULE", ref=ref, note=note))
        notes = [] if rec.approved_on else ["승인일 확인 필요"]
        if prod is None or not rec.materials:
            notes.append("재질·제조업소 확인 필요(같은 모델 수입신고서 없음)")
        else:
            notes.append("재질은 같은 모델 수입신고서 기준 - 확인 필요")
        rec.memo = " · ".join(notes)
        records.save(rec, shipper_id)
        saved.append(record_no)
    return saved


def models_without_record(shipper_id: str) -> list[str]:
    """서류검사 신고만 있고 실적(정밀 실적 폴더·정밀 신고서·성적서)이 없는 모델(LSY 12/04 결정).
    서류 신고 번호는 실적이 아니라서 실적으로 만들지 않는다 → 담당자가 실적번호를 찾아 넣는다."""
    with_record = {
        history_sheet.model_key(m) for rec, _ in store.list_records() for m in rec.products
    }
    out = {
        str(p.get("model", "")).upper()
        for p in products_for(shipper_id)
        if p.get("model") and p.get("inspection_type") != "정밀"
    }
    # '-'처럼 모델 코드가 아닌 값은 뺀다(B사 신고서에 모델이 '-'로 들어옴, 12/04)
    return sorted(
        m
        for m in out
        if history_sheet.model_key(m) and history_sheet.model_key(m) not in with_record
    )


def display_label(model: str, product_en: str) -> str:
    """모델 칸에 보일 이름(순수 함수). 숫자가 있는 모델 코드면 모델, 아니면 영문 제품명(없으면 모델)."""
    m = (model or "").strip()
    if m and re.search(r"\d", m):
        return m
    return " ".join((product_en or "").split()).upper() or m


def declarations_overview(shipper_id: str) -> list[dict]:
    """모델별 수입신고서 전부(접수번호·날짜·검사 구분·제조사·재질)와 그 모델이 들어간 실적번호.
    규칙을 눈으로 보려는 확인용 표(LSY 12/04). 실적을 새로 만들지 않는다 → 탭 4 실적 고르기에 영향 없음."""
    recs = [rec for rec, _ in store.list_records(shipper_id)]
    raw = (
        history_sheet.sheet_raw(shipper_id) if USE_HISTORY_SHEET else {}
    )  # 연결 끄면 남은 확인용 파일도 안 읽음
    out = []
    for p in products_for(shipper_id):
        model = str(p.get("model", "")).upper()
        key = history_sheet.model_key(model)
        nos = sorted(
            r.record_no
            for r in recs
            if key and key in {history_sheet.model_key(m) for m in r.products}
        )
        if not key:
            # 모델 코드 없는 신고서(내솥 등): 공유본 X열 영문 제품명이 같은 줄의 실적번호(12/04)
            key = history_sheet.name_key(str(p.get("product_en", "")))
            nos = sorted(raw.get(key, {}).get("nos", [])) if key else []
        # 정밀검사 신고서이고 그 접수번호로 실적이 등록돼 있으면 그 자체가 실적(12/04 B사: 모델명이 없어
        # 모델로는 실적과 못 이어져 '추측'으로만 보이던 문제 — 실적번호 폴더 = 그 신고서 접수번호)
        own = p.get("receipt_no")
        if p.get("inspection_type") == "정밀" and own and own in {r.record_no for r in recs}:
            nos = sorted({*nos, own})
        is_record = p.get("inspection_type") == "정밀" and own in nos
        out.append(
            {
                "model": model or f"(모델 없음) {p.get('product_en', '')}".strip(),
                # 화면에 보일 이름(12/04 LSY): 숫자가 든 모델 코드면 그대로, 아니면 영문 제품명 전체
                # (B사 'STONEWARE (WHITE SET)'이 괄호 안 'WHITE SET'만 보이던 문제, '(모델 없음)' 글자도 빼고)
                "label": display_label(model, str(p.get("product_en", ""))),
                "receipt_no": p.get("receipt_no", ""),
                "receipt_date": p.get("receipt_date", ""),
                "accepted_date": p.get("accepted_date", ""),
                "inspection_type": p.get("inspection_type", ""),
                "maker_code": p.get("maker_code", ""),
                "maker_address": p.get("maker_address", ""),
                "product_ko": p.get("product_ko", ""),
                "materials": p.get("materials") or [],
                "record_nos": nos,
                # 검역 이력 공유본 V열 원래 글자(확인용) — 확인 필요인데 여기 값이 있으면 읽는 규칙 문제
                "sheet_value": " / ".join(raw.get(key, {}).get("raw", [])),
                "status": "실적" if is_record else ("실적 연결됨" if nos else "확인 필요"),
            }
        )
    return _guess(_one_per_model(out), recs)


def _one_per_model(rows: list[dict]) -> list[dict]:
    """같은 모델은 1줄(최신 접수 기준), 다른 접수번호는 other_receipts로(LSY 12/04)."""
    by: dict[str, list[dict]] = {}
    for r in rows:
        by.setdefault(r["model"], []).append(r)
    out = []
    for _model, rs in sorted(by.items()):
        rs.sort(key=lambda d: (d["receipt_date"] or "", d["receipt_no"]), reverse=True)
        top = dict(rs[0])
        top["other_receipts"] = [
            f"{d['receipt_no']} ({d['receipt_date'] or '날짜 없음'}, {d['inspection_type'] or '-'})"
            for d in rs[1:]
        ]
        top["record_nos"] = sorted({n for d in rs for n in d["record_nos"]})
        stats = {d["status"] for d in rs}
        top["status"] = next(st for st in ("실적", "실적 연결됨", "확인 필요") if st in stats)
        out.append(top)
    return out


def _guess(rows: list[dict], recs: list) -> list[dict]:
    """확인 필요 모델에 규칙으로 추측(탭 4 실적 고르기 choose_record, 기존 precise.choose_approval 규칙).
    같은 공장 + 같은 품명 + 재질 모두 포함 + 그 신고 접수일에 유효 → 재질 가장 많이 포함(같으면 최신).
    추측일 뿐이라 실적에 연결하지 않고 표에만 보인다."""
    from datetime import date

    from app.a3_judge.record_pick.rank import choose_record

    for r in rows:
        r["guess"], r["guess_note"] = "", ""
        if r["status"] != "확인 필요":
            continue
        try:
            on = date.fromisoformat(r["receipt_date"][:10])
        except ValueError:
            on = date.today()
        got = choose_record(
            recs,
            r["materials"],
            r["maker_code"],
            r.get("maker_address", ""),
            r.get("product_ko", ""),
            on,
        )
        r["guess"] = got.value or ""
        r["guess_note"] = got.note
    return rows


# 검역 이력 (공유본) 시트에서 실적번호 가져오기 — 끔(LSY 12/04). 다시 쓰려면 True. 코드(history_sheet.py)는 남겨 둠
USE_HISTORY_SHEET = False


def fill_from_decl(shipper_id: str) -> list[str]:
    """제조업소·재질이 빈 실적 → 그 실적 모델의 최근 수입신고서(같은 폴더에서 가져온 것)로 채운다(12/04 LSY).
    있는 값은 덮지 않는다. 채운 실적은 메모에 '확인 필요'."""
    filled = []
    for rec, _ in store.list_records(shipper_id):
        if rec.factory_code and rec.materials:
            continue
        prod = next(
            (p for m in rec.products if (p := latest_for_model(shipper_id, m.upper()))), None
        )
        if not prod:
            continue
        before = (rec.factory_code, list(rec.materials))
        rec.factory_code = rec.factory_code or prod.get("maker_code") or ""
        rec.factory_name = rec.factory_name or prod.get("maker_name") or ""
        rec.factory_address = rec.factory_address or prod.get("maker_address") or ""
        rec.materials = rec.materials or list(prod.get("materials") or [])
        if (rec.factory_code, rec.materials) == before:
            continue
        note = "제조업소·재질은 같은 모델 수입신고서 기준 - 확인 필요"
        if note not in rec.memo:
            rec.memo = " · ".join(x for x in (rec.memo, note) if x)
        records.save(rec, shipper_id)
        filled.append(rec.record_no)
    return filled


def _records_in_order(
    shipper_id: str, record_dirs: list[tuple[str, str, str]], root: str, h: dict, out: dict
) -> list[str]:
    """실적 찾는 순서(LSY 12/04): ① 폴더('정밀 실적' 폴더·정밀 신고서·성적서) → ② 검역 이력 공유본(①에 없는 모델만)
    → 빈 제조업소·재질은 같은 모델 수입신고서로."""
    folder_nos = register_record_folders(shipper_id, record_dirs)
    have = {m.upper() for rec, _ in store.list_records(shipper_id) for m in rec.products}
    if USE_HISTORY_SHEET:
        sheet_nos, msg = history_sheet.import_sheet(shipper_id, root, h, have)
    else:
        sheet_nos, msg = [], ""  # 연결 끔(LSY 12/04: 관세청 검사검역내역으로 직접 해 보기로)
    out["sheet_records"], out["sheet_msg"] = sheet_nos, msg
    out["filled"] = fill_from_decl(shipper_id)
    return list(dict.fromkeys(folder_nos + sheet_nos))


def import_from_drive(shipper_id: str, known: set[str], force: bool = False) -> dict:
    """{ok, reason, found, new, products, records, skipped, upload_id}. 연결·폴더 없으면 ok=False + 이유."""
    try:
        return _import_from_drive(shipper_id, known, force)
    finally:
        progress.clear(shipper_id)


def _import_from_drive(shipper_id: str, known: set[str], force: bool) -> dict:
    st = drive.status()
    h = google_auth.headers()
    if not st.get("ok") or not h:
        return {"ok": False, "reason": "구글 드라이브 연결 필요(연결 설정에서 로그인)"}
    root = get_settings().drive_inbox_folder_id
    if not root:
        return {"ok": False, "reason": "DRIVE_INBOX_FOLDER_ID가 .env에 없습니다"}
    shipper, why = _shipper_folder(shipper_id, root, h)
    if not shipper:
        return {"ok": False, "reason": why}
    docs = _find(shipper["id"], DOCS_DIRS, h)
    if not docs:
        return {"ok": False, "reason": f"화주 폴더에 '{DOCS_DIRS[0]}' 폴더가 없습니다"}
    record_dirs: list[tuple[str, str, str]] = []
    photos: set[str] = set()
    specs: list[dict] = []
    files = _walk(docs["id"], h, found=record_dirs, photos=photos, specs=specs)
    _save_photo_models(shipper_id, photos)
    _save_photo_specs(shipper_id, specs)
    seen = {} if force else _load_seen()
    todo = [f for f in files if seen.get(f["id"]) != f.get("modifiedTime", "1")]
    got: list[tuple[str, bytes]] = []
    folders: list[str] = []
    names: list[str] = []
    for i, f in enumerate(todo):
        progress.set_progress(shipper_id, "download", i, len(todo))
        d = drive.download_doc(f)
        if d:
            got.append(d)
            folders.append(str(f.get("_folder", "")))
            names.append(str(f.get("_folder_name", "")))
    out = {
        "ok": True,
        "reason": "",
        "found": len(files),
        "new": len(got),
        "products": 0,
        "records": [],
        "skipped": [],
        "doc_only": 0,
        "upload_id": "",
        # 찾은 '정밀 실적' 폴더 번호(몇 개 읽었는지 화면에 보여 확인용, 12/04)
        "record_dirs": sorted({no for no, _, _ in record_dirs}),
    }
    if not got:
        out["records"] = _records_in_order(shipper_id, record_dirs, root, h, out)
        out["need_record"] = models_without_record(shipper_id)
        return out
    progress.set_progress(shipper_id, "register", len(todo), len(todo))
    body = create_upload(shipper_id, got, known, folders, names)
    res = commit_upload(body["upload_id"], [])
    seen = _load_seen()
    for f in todo:
        seen[f["id"]] = f.get("modifiedTime", "1")
    _save_seen(seen)
    log.info("drive import %s: %d files, %d products", shipper_id, len(got), res["products"])
    out.update(
        products=res["products"],
        # 폴더 실적은 수입신고서 등록 뒤에(재질 기준)
        records=list(
            dict.fromkeys(res["records"] + _records_in_order(shipper_id, record_dirs, root, h, out))
        ),
        skipped=res["skipped"],
        doc_only=res.get("doc_only", 0),
        upload_id=body["upload_id"],
    )
    out["need_record"] = models_without_record(shipper_id)
    return out


def import_item_codes(shipper_id: str, force: bool = False) -> dict:
    """선적서류 폴더의 수입신고서 → 품목코드 표(12/04). 오래 걸려(폴더 전체·OCR) 가져오기와 분리, 따로 버튼(12/04)."""
    try:
        return shipping_decl.import_item_codes(shipper_id, force)
    except Exception as e:  # noqa: BLE001 - 드라이브·OCR 오류는 이유만 돌려준다
        log.warning("shipping decl failed: %s", type(e).__name__)
        return {"ok": False, "reason": f"선적서류 수입신고서 읽기 실패({type(e).__name__})"}
    finally:
        progress.clear(shipper_id)
