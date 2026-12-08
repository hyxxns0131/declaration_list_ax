"""실적 관리 빈 칸 채우기(HS 요청 12/07). 담당: KHS

근거가 있는 값만 넣는다(AGENTS 0-5). 이미 있는 값은 덮지 않는다.
근거 순서(빈 칸만):
1. 검역 이력 공유본의 '<화주> 실적DB' 탭(Supabase samc_sheet_rows, 로그인 읽기만): 실적번호마다
   검체 재질·부품·색상·신청일. A기업은 검체 줄(부품·검체 재질)이 따로 있고,
   B기업은 줄마다 재질 구분(= 재질)·색상만 있다(부품 칸은 원본에 비어 있음). 근거 HISTORY.
2. 검역 이력 공유본의 화주 탭(A기업·B기업)과 이 프로그램의 검역이력 행: 이 실적번호를 쓴 행의 재질·색상.
3. 신청일: 유니패스 검사검역내역(실적접수번호 → 통지번호, live 모드에서만). 근거 UNIPASS.
그래도 비면 화면·엑셀에 빨간 '확인 필요'(service.NEED_HEADS).
유니패스에서 못 찾은 실적은 하루 동안 다시 묻지 않는다(한 번에 최대 40번 묻기 때문).
"""

import re

from app.a2_registry.records import service as records
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.fields import Evidence
from app.core.schema.history import C_MATERIAL, C_RECORD, COLOR_COLUMN, HistoryRow
from app.core.schema.record import Record, SamplePart
from app.core.storage import public_db, work_db
from app.core.storage import work_db_more as store
from app.core.unipass import client as unipass

DEFAULT_PREFIXES = ["2BB", "2BD", "2BH", "2CE", "2BC"]  # 기존 도구에서 확인된 통지번호 앞 글자
MISS_KEY = "inspection-miss:"
MISS_HOURS = 24
SHEET_KEY = "history-sheet:"  # 공유본 탭 캐시(로컬 SQLite, 1시간)
SHEET_HOURS = 1
HISTORY_NOTE = "검체 재질·색상: 이 실적을 쓴 검역이력 행(시험성적서 확인 필요)"
DB_NOTE = "검체 재질·부품·색상·신청일: 검역 이력 실적DB 탭(시험성적서 확인 필요)"
EMPTY = {"", "-", "none", "nan"}


def _clean(v: object) -> str:
    t = str(v if v is not None else "").strip()
    return "" if t.lower() in EMPTY else t


def _split(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,\n]", text or "") if _clean(x)]


def _no(v: object) -> list[str]:
    return re.findall(r"\d{12}", _clean(v).replace(".0", ""))


def _date(v: object) -> str:
    m = re.match(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", _clean(v))
    return f"{m[1]}-{int(m[2]):02d}-{int(m[3]):02d}" if m else ""


def rows_by_record(rows: list[HistoryRow]) -> dict[str, list[HistoryRow]]:
    out: dict[str, list[HistoryRow]] = {}
    for r in rows:
        for no in re.findall(r"\d{12}", r.text(C_RECORD)):
            out.setdefault(no, []).append(r)
    return out


def _pairs(rows: list[HistoryRow]) -> list[tuple[str, str]]:
    return [(r.text(C_MATERIAL), r.text(COLOR_COLUMN)) for r in rows]


def parts_from_pairs(pairs: list[tuple[str, str]]) -> list[SamplePart]:
    """(재질 글자, 색상 글자) 목록 → 검체(재질마다 1개). 색상은 모아 모든 검체에. 순수 함수."""
    mats = list(dict.fromkeys(m for mt, _ in pairs for m in _split(mt)))
    colors = ", ".join(dict.fromkeys(c for _, ct in pairs for c in _split(ct)))
    return [SamplePart(material=m, color=colors) for m in mats]


def parts_from_history(rows: list[HistoryRow]) -> list[SamplePart]:
    return parts_from_pairs(_pairs(rows))


# ── 검역 이력 공유본(Supabase, 로그인 읽기만) ──
def _sheet(name: str, token: str | None) -> list[dict]:
    key = SHEET_KEY + name
    got = store.cache_get(key, max_age_hours=SHEET_HOURS)
    if isinstance(got, list):
        return got
    if not token:
        return []
    out: list[dict] = []
    try:
        while True:
            part = public_db.select(
                "samc_sheet_rows",
                {
                    "select": "row_no,cells",
                    "sheet": f"eq.{name}",
                    "order": "row_no",
                    "offset": str(len(out)),
                },
                user_token=token,
                limit=1000,
            )
            out += [r.get("cells") or {} for r in part]
            if len(part) < 1000:
                break
    except AppError:
        return []
    store.cache_put(key, out)
    return out


def _col(cells: dict, start: str) -> str:
    for k, v in cells.items():
        if k.startswith(start):
            return _clean(v)
    return ""


def db_index(cells_list: list[dict]) -> dict[str, list[dict]]:
    """실적DB 탭 줄 → {실적번호: [줄…]}."""
    out: dict[str, list[dict]] = {}
    for c in cells_list:
        for no in _no(c.get("실적접수번호")):
            out.setdefault(no, []).append(c)
    return out


def tab_index(cells_list: list[dict]) -> dict[str, list[tuple[str, str]]]:
    """화주 탭 줄 → {실적번호: [(재질, 색상)…]}."""
    out: dict[str, list[tuple[str, str]]] = {}
    for c in cells_list:
        pair = (_col(c, "재질 (재질 코드명"), _clean(c.get("색상")))
        for no in _no(_col(c, "실적접수번호")):
            out.setdefault(no, []).append(pair)
    return out


def db_samples(rows: list[dict]) -> list[SamplePart]:
    """실적DB 줄 → 검체. 검체 줄(부품·검체 재질)이 있으면 그것만, 없으면 재질 구분(재질)·색상. 순수 함수."""
    sample = [c for c in rows if _clean(c.get("부품")) or _clean(c.get("검체 재질"))]
    out: list[SamplePart] = []
    if sample:
        for c in sample:
            out.append(
                SamplePart(
                    material=_clean(c.get("검체 재질")),
                    part=_clean(c.get("부품")),
                    color=_clean(c.get("색상")),
                    model=model_of(_clean(c.get("제품명"))),
                    spec=_clean(c.get("규격 구분")),
                )
            )
    else:
        for c in rows:
            for m in _split(_clean(c.get("재질 구분"))) or [""]:
                out.append(
                    SamplePart(
                        material=m,
                        color=_clean(c.get("색상")),
                        model=model_of(_clean(c.get("제품명"))),
                        spec=_clean(c.get("규격 구분")),
                    )
                )
    seen: set[tuple[str, str, str]] = set()
    uniq = []
    for p in out:
        k = (p.material, p.part, p.color)
        if any(k) and k not in seen:
            seen.add(k)
            uniq.append(p)
    return uniq


NO_NAME_RE = re.compile(r"^\(?\s*제품명\s*없음\s*\)?$")


def model_of(name: str) -> str:
    """실적DB 제품명 → 모델. '전기보온밥솥(CRP-PW1085FD)' → 'CRP-PW1085FD', '(제품명 없음)' → ''.
    괄호 안이 모델 코드처럼(영문·숫자) 보이면 그것, 아니면 이름 그대로(B사는 영문 제품명이 곧 모델)."""
    name = _clean(name)
    if not name or NO_NAME_RE.match(name):
        return ""
    m = re.findall(r"\(([A-Za-z0-9][A-Za-z0-9\-_/ .]*[A-Za-z0-9])\)", name)
    return m[-1].strip() if m else name


def model_key(model: str) -> str:
    """모델 비교용: 영문·숫자만 대문자로('CRP-PW1085FD' = 'CRPPW1085FD')."""
    return re.sub(r"[^0-9A-Z가-힣]", "", (model or "").upper())


def _edit1(a: str, b: str) -> bool:
    """글자 1개만 다름(바꿈·넣음·뺌)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) == len(b)) :] == b[i + 1 :]


def fix_materials(names: list[str], known: frozenset[str] | set[str]) -> list[str]:
    """재질 오타 고치기(HS 요청 12/08: '고무재, 고무제' → '고무제'). 공식 재질 코드명이 아니고 공식 이름과
    글자 1개만 다르면 그 공식 이름으로 바꾸고 겹치면 하나만 남긴다. 확실하지 않은 이름은 그대로 둔다."""
    out: list[str] = []
    for n in names:
        n = n.strip()
        if known and n not in known and len(n) >= 3:
            near = [k for k in known if _edit1(n, k)]
            if len(near) == 1:
                n = near[0]
        if n and n not in out:
            out.append(n)
    return out


def _same(a: str, b: str) -> bool:
    a, b = a.replace(" ", "").lower(), b.replace(" ", "").lower()
    return bool(a and b) and (a == b or a in b or b in a)


def merge_parts(have: list[SamplePart], got: list[SamplePart]) -> bool:
    """have의 빈 칸만 got으로 채운다(재질이 같은 검체끼리, 재질이 빈 검체는 남은 것 순서대로). 바뀌면 True."""
    changed = False
    left = list(got)
    for p in have:
        hit = next(
            (g for g in left if _same(p.material, g.material) and p.part and _same(p.part, g.part)),
            None,
        )
        # 재질만 같은 실적DB 줄은, 검체 부위가 비었거나 검체가 1개뿐일 때만 쓴다
        # (부위가 다른 검체에 엉뚱한 색이 붙던 문제, HS 12/08 재수집 점검)
        if hit is None and (not p.part or len(have) == 1):
            hit = next((g for g in left if _same(p.material, g.material)), None)
        if hit is None and not p.material:
            hit = left[0] if left else None
        if hit is None:
            continue
        left.remove(hit)
        for f in ("material", "part", "color", "model", "spec"):
            val = _color_for(p, hit.color, len(have)) if f == "color" else getattr(hit, f)
            if not getattr(p, f) and val:
                setattr(p, f, val)
                changed = True
    return changed


def _color_for(p: SamplePart, color: str, count: int) -> str:
    """실적DB 색상 칸 → 이 검체의 색. 쉼표로 여러 색이면 검체 부위 이름에 들어 있는 색 하나만
    ('CARIBBEAN BLUE SPOON' ← 'CARIBBEAN BLUE, MERINGUE, …'). 못 고르면 검체가 1개일 때만 그대로 쓴다."""
    items = [c.strip() for c in (color or "").split(",") if c.strip()]
    if len(items) <= 1:
        return color.strip() if count == 1 or not p.part or _same(color, p.part) else ""
    part = p.part.upper()
    hits = [c for c in items if re.sub(r"\s*(BOWL|SPOON|PLATE|CUP)$", "", c.upper()) in part]
    if len(hits) == 1:
        return re.sub(r"\s*(BOWL|SPOON|PLATE|CUP)$", "", hits[0], flags=re.IGNORECASE)
    return color.strip() if count == 1 else ""


def _empty_parts(parts: list[SamplePart]) -> bool:
    return not parts or all(not (p.material or p.part or p.color) for p in parts)


def _from_history_guess(rec: Record) -> bool:
    return any(e.note == HISTORY_NOTE for e in rec.evidence)


def _approval(record_no: str, prefixes: list[str]) -> dict | None:
    if store.cache_get(MISS_KEY + record_no, max_age_hours=MISS_HOURS):
        return None
    info = unipass.find_approval(record_no, prefixes)
    if info is None and get_settings().unipass_mode == "live":
        store.cache_put(MISS_KEY + record_no, True)
    return info


def _prefixes() -> list[str]:
    known = [r.ntfc_no[:3] for r, _ in store.list_records() if r.ntfc_no]
    return list(dict.fromkeys(known + DEFAULT_PREFIXES))


def fill_record(
    rec: Record,
    rows: list[HistoryRow],
    prefixes: list[str] | None,
    db_rows: list[dict] | None = None,
    tab_pairs: list[tuple[str, str]] | None = None,
) -> list[str]:
    """rec을 고친다. 돌려주는 값: 채운 칸 이름. prefixes=None이면 유니패스를 부르지 않는다."""
    done: list[str] = []
    db_rows = db_rows or []
    before = [(p.material, p.part, p.color) for p in rec.sample_parts]
    before_ms = [(p.model, p.spec) for p in rec.sample_parts]
    db_used = False

    # 1. 실적DB 탭
    if db_rows:
        if not rec.applied_on:
            d = next((_date(c.get("신청일")) for c in db_rows if _date(c.get("신청일"))), "")
            if d:
                rec.applied_on = d
                rec.approved_on = (
                    rec.approved_on
                    or next(
                        (_date(c.get("승인일")) for c in db_rows if _date(c.get("승인일"))), None
                    )
                    or None
                )
                done.append("신청일")
                db_used = True
        got = db_samples(db_rows)
        if got:
            real = any(p.part for p in got)
            if _empty_parts(rec.sample_parts) or (real and _from_history_guess(rec)):
                rec.sample_parts = got
                db_used = True
            elif merge_parts(rec.sample_parts, got):
                db_used = True
        # 규격 구분(재질 구분)은 넣지 않는다: 실적DB 탭 값은 성적서가 아니라서, 판단(a3_judge)이 이것을 성적서 값으로
        # 쓰면 성적서와 다른 구분이 들어간다(12/07 담당자 답변: 성적서 우선, HS 12/08 확인).
        if db_used:
            rec.evidence.append(
                Evidence(source="HISTORY", ref=f"record:{rec.record_no}", note=DB_NOTE)
            )

    # 2. 화주 탭 + 이 프로그램의 검역이력 행
    pairs = (tab_pairs or []) + _pairs(rows)
    if pairs:
        guess = parts_from_pairs(pairs)
        hist_used = False
        if guess and _empty_parts(rec.sample_parts):
            rec.sample_parts = guess
            hist_used = True
        elif guess and merge_parts(rec.sample_parts, guess):
            hist_used = True
        colors = guess[0].color if guess else ""
        if colors and rec.sample_parts and all(not p.color for p in rec.sample_parts):
            for p in rec.sample_parts:
                p.color = colors
            hist_used = True
        if hist_used:
            rec.evidence.append(
                Evidence(source="HISTORY", ref=f"record:{rec.record_no}", note=HISTORY_NOTE)
            )

    after = [(p.material, p.part, p.color) for p in rec.sample_parts]
    if after != before:
        for i, name in enumerate(("검체 재질", "부품", "색상")):
            was = any(b[i] for b in before)
            if not was and any(a[i] for a in after):
                done.append(name)

    # 3. 신청일: 유니패스
    if not rec.applied_on and prefixes is not None and re.fullmatch(r"\d{12}", rec.record_no):
        info = _approval(rec.record_no, prefixes)
        if info and info.get("applied"):
            rec.applied_on = info["applied"]
            rec.approved_on = rec.approved_on or info.get("approved") or None
            rec.ntfc_no = rec.ntfc_no or info.get("ntfc", "")
            rec.evidence.append(
                Evidence(
                    source="UNIPASS",
                    ref=f"inspection:{info.get('ntfc', '')}",
                    note="신청일: 유니패스 검사검역내역",
                )
            )
            done.append("신청일")
    if not done and (after != before or db_used):
        done.append("검체")
    if not done and [(p.model, p.spec) for p in rec.sample_parts] != before_ms:
        done.append("검체 모델·규격 구분")
    return done


def fill_blanks(
    shipper_id: str,
    use_unipass: bool = True,
    user_token: str | None = None,
    known_materials: frozenset[str] | None = None,
) -> dict:
    """{filled: {실적번호: [칸…]}, checked}. 바뀐 실적만 저장한다. known_materials가 있으면 재질 오타도 고친다."""
    by_no = rows_by_record(work_db.list_rows(shipper_id))
    co = f"{shipper_id.upper()}기업"  # 공유본 화주 탭 이름(가명)
    db = db_index(_sheet(f"{co} 실적DB", user_token))
    tab = tab_index(_sheet(co, user_token))
    prefixes = _prefixes() if use_unipass else None
    filled: dict[str, list[str]] = {}
    recs = store.list_records(shipper_id)
    for rec, sid in recs:
        done = fill_record(
            rec,
            by_no.get(rec.record_no, []),
            prefixes,
            db.get(rec.record_no),
            tab.get(rec.record_no),
        )
        if known_materials:
            fixed = fix_materials(rec.materials, known_materials)
            if fixed != rec.materials:
                rec.evidence.append(
                    Evidence(
                        source="RULE",
                        ref=f"record:{rec.record_no}",
                        note=f"재질 오타 고침: {', '.join(m for m in rec.materials if m not in fixed)}",
                    )
                )
                rec.materials = fixed
                done.append("재질 오타")
        if done:
            records.save(rec, sid)
            filled[rec.record_no] = done
    return {"filled": filled, "checked": len(recs)}
