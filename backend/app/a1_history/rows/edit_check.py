"""검역이력 최종 확인 표: 담당자가 고친 칸 검사 → 테두리 표시(HS 지시 12/09). 담당: KHS

표시(한 칸에 하나, 우선순위 오류 > 참고 > 문제 없음). 값은 바꾸지 않고 표시만 한다(최종 판단은 담당자, AGENTS 0-5).
- error(오류): 굵은 빨간 실선 + 오른쪽 위 빨간 세모 + ⛔
- note(참고): 얇은 빨간 점선 — 고친 값이 B/L·CI·PL 원본과 다름(원본 값을 같이 보여 줌)
- ok(고쳤고 문제없음): 초록 테두리

검사
1. 형식(오류): B/L이 같은 화주의 기존 B/L 형식과 다름 · 선적일 ≤ 입항일 ≤ 반입일이 아님 ·
   반입지 코드 8자리, 도착항·선적항 코드 5자리가 아님 · 수량·중량이 숫자가 아니거나 0 이하
2. 서류 대조: 원본과 다르면 참고, 고친 B/L이 올라온 서류 어디에도 없으면 오류
3. 같은 신고건 안(오류): 같은 B/L인데 모선명·입항일 등이 한 행만 다름 · 수량 합계가 PL 합계와 다름(그 칸들 모두)
   B/L을 바꿔 행이 다른 신고건으로 옮겨 가는 것은 화면이 저장 뒤 확인 창으로 묻는다.
고친 칸이 있는 행·신고건만 검사한다(고친 칸이 없으면 LSY 판단 색만).
"""

import re
from datetime import date

from app.core.schema.document import ParsedDocument
from app.core.schema.fields import Field
from app.core.schema.history import C_ARRIVAL, C_BL, C_CARTONS, C_NET, C_QTY, C_VESSEL, HistoryRow
from app.core.storage import work_db, work_db_more

LEVEL_ERROR, LEVEL_NOTE, LEVEL_OK = "error", "note", "ok"
RANK = {LEVEL_OK: 0, LEVEL_NOTE: 1, LEVEL_ERROR: 2}

C_SHIP_DATE, C_ENTRY_DATE = "선적일", "입항일"
DATE_ORDER = (C_SHIP_DATE, C_ENTRY_DATE, C_ARRIVAL)  # 선적일 ≤ 입항일 ≤ 반입일
CODE_LENGTH = {
    "반입지 코드": 8,
    "도착항 코드": 5,
    "선적항 코드": 5,
}  # 장치장 부호 8자리, 항구 코드 5자리
QTY_COLUMNS = (C_QTY, C_CARTONS, C_NET)  # 수량·중량
# 같은 B/L이면 같아야 하는 칸(한 행만 다르면 오류)
SAME_PER_BL = (
    C_VESSEL,
    C_ENTRY_DATE,
    C_SHIP_DATE,
    C_ARRIVAL,
    "반입지 코드",
    "도착항 코드",
    "선적항 코드",
)
DOC_KEYS = (("BL", "B/L"), ("CI", "CI"), ("PL", "PL"))
DATE_RE = re.compile(r"^(\d{4})[-./](\d{1,2})[-./](\d{1,2})")

Result = dict[str, dict[str, dict[str, str]]]  # {row_id: {칸: {level, reason}}}


def _text(v: object) -> str:
    return "" if v is None else str(v).strip()


def _num(v: object) -> float | None:
    try:
        return float(_text(v).replace(",", ""))
    except ValueError:
        return None


def _same(a: object, b: object) -> bool:
    na, nb = _num(a), _num(b)
    if na is not None and nb is not None:
        return abs(na - nb) < 1e-6
    return _text(a).upper() == _text(b).upper()


def _date(v: object) -> date | None:
    m = DATE_RE.match(_text(v))
    if not m:
        return None
    try:
        return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def bl_shape(bl: str) -> str:
    """B/L 형식: 글자 → A, 숫자 → 9 (FGLGZ2611006 → AAAAA9999999)."""
    return re.sub(r"[A-Z]", "A", re.sub(r"\d", "9", _text(bl).upper()))


def _put(out: Result, row_id: str, column: str, level: str, reason: str) -> None:
    """한 칸에 하나: 오류 > 참고 > 문제 없음. 같은 단계면 이유를 이어 붙인다."""
    cell = out.setdefault(row_id, {})
    old = cell.get(column)
    if old is None or RANK[level] > RANK[old["level"]]:
        cell[column] = {"level": level, "reason": reason}
    elif RANK[level] == RANK[old["level"]] and reason and reason not in old["reason"]:
        old["reason"] = "; ".join(x for x in (old["reason"], reason) if x)


# ── 1. 형식 ──
def format_error(column: str, value: object, *, bl_shapes: set[str] | None = None) -> str:
    """한 칸 형식 오류 이유. 없으면 "". 순수 함수."""
    text = _text(value)
    if not text:
        return ""
    if column == C_BL and bl_shapes and bl_shape(text) not in bl_shapes:
        return "같은 화주의 기존 B/L 형식과 다름"
    if column in CODE_LENGTH and len(text) != CODE_LENGTH[column]:
        return f"{CODE_LENGTH[column]}자리가 아님"
    if column in QTY_COLUMNS:
        n = _num(text)
        if n is None:
            return "숫자가 아님"
        if n <= 0:
            return "0 이하"
    if column in DATE_ORDER and _date(text) is None:
        return "날짜 형식이 아님(예: 2026-11-15)"
    return ""


def date_order_error(row: HistoryRow) -> str:
    """선적일 ≤ 입항일 ≤ 반입일이 아니면 이유. 빈 날짜는 건너뜀."""
    known = [(c, d) for c in DATE_ORDER if (d := _date(row.text(c))) is not None]
    for (c1, d1), (c2, d2) in zip(known, known[1:], strict=False):
        if d1 > d2:
            return f"{c1} {d1} > {c2} {d2} (선적일 ≤ 입항일 ≤ 반입일이어야 함)"
    return ""


def changed(cell: Field | None) -> bool:
    """담당자가 실제로 값을 바꾼 칸인지. 저장만 하고 값이 프로그램 값과 같으면 고친 칸이 아니다(HS 12/11:
    B/L 칸을 열었다 그대로 저장하거나 [취소]로 되돌린 칸에 '수정' 테두리가 붙던 문제)."""
    return (
        cell is not None
        and cell.final_value is not None
        and not _same(cell.final_value, cell.ai_value)
    )


# ── 2. 서류 대조 ──
def doc_values(items: list[dict], column: str) -> list[tuple[str, object]]:
    """이 칸 서류 대조 항목의 원본 값 [(서류, 값)] — B/L·CI·PL."""
    out: list[tuple[str, object]] = []
    for it in items:
        if it.get("cell") == column:
            out += [(label, it.get(k)) for k, label in DOC_KEYS if _text(it.get(k))]
    return out


def note_reason(cell: Field, originals: list[tuple[str, object]]) -> str:
    """고친 값이 원본(B/L·CI·PL)과 다르면 '원본과 다름 — CI 120 / PL 118'. 원본 중 하나와 같거나 원본이 없으면 ""."""
    if not originals or any(_same(cell.final_value, v) for _, v in originals):
        return ""
    return "원본과 다름 — " + " / ".join(f"{s} {_text(v)}" for s, v in originals)


def _ai_originals(cell: Field) -> list[tuple[str, object]]:
    """대조 항목이 없는 칸: 프로그램 값을 서류(B/L·CI·PL)에서 읽었으면 그것을 원본으로."""
    srcs = [e.source for e in cell.evidence if e.source in ("BL", "CI", "PL")]
    if not srcs or not _text(cell.ai_value):
        return []
    return [("B/L" if srcs[0] == "BL" else srcs[0], cell.ai_value)]


# ── 3. 같은 신고건 안 ──
def odd_one_out(rows: list[HistoryRow], column: str) -> list[HistoryRow]:
    """같은 B/L 행들에서 한 행만 다른 값이면 그 행. 둘뿐이라 어느 쪽인지 모르면 고친 쪽."""
    vals = [(r, _text(r.text(column)).upper()) for r in rows if _text(r.text(column))]
    if len(vals) < 2 or len({v for _, v in vals}) != 2:
        return []
    counts: dict[str, int] = {}
    for _, v in vals:
        counts[v] = counts.get(v, 0) + 1
    single = [v for v, n in counts.items() if n == 1]
    if len(vals) > 2 and len(single) == 1:
        return [r for r, v in vals if v == single[0]]
    if len(vals) == 2:
        return [r for r, _ in vals if changed(r.cells.get(column))]
    return []


def pl_totals(docs: list[ParsedDocument]) -> dict[str, float]:
    """PL(없으면 CI) 합계: 카톤 수·순중량·입수. 가장 최근에 올린 서류 기준."""
    pl = [d for d in docs if d.doc_type == "PL"] or [d for d in docs if d.doc_type == "CI"]
    if not pl:
        return {}
    d = pl[-1]
    out: dict[str, float] = {}
    cartons = d.total_cartons or sum((ln.cartons or 0) for ln in d.lines)
    if cartons:
        out[C_CARTONS] = float(cartons)
    net = sum((ln.net_kg or 0) for ln in d.lines)
    if net:
        out[C_NET] = float(net)
    qty = sum((ln.pcs() or 0) for ln in d.lines)
    if qty:
        out[C_QTY] = float(qty)
    return out


# ── 전체 ──
def check_rows(
    rows: list[HistoryRow],
    groups: list[list[str]],
    items: dict[str, list[dict]],
    doc_bls: set[str],
    totals: dict[str, dict[str, float]],
) -> Result:
    """순수 함수. groups = 신고건별 row_id, items = 행별 서류 대조 항목, totals = 원본 B/L → PL 합계."""
    out: Result = {}
    by_id = {r.row_id: r for r in rows}
    edited = {r.row_id: {c for c, f in r.cells.items() if changed(f)} for r in rows}
    base_shapes = {bl_shape(b) for b in doc_bls}
    for r in rows:
        if not edited[r.row_id]:
            continue
        # 기존 B/L 형식 = 서류 B/L + 다른 행의 (고치지 않은) B/L
        shapes = base_shapes | {
            bl_shape(o.text(C_BL))
            for o in rows
            if o.row_id != r.row_id and o.text(C_BL) and C_BL not in edited[o.row_id]
        }
        for column in edited[r.row_id]:
            cell = r.cells[column]
            err = format_error(column, cell.final_value, bl_shapes=shapes)
            if column == C_BL and not err and doc_bls:
                if _text(cell.final_value).upper() not in doc_bls:
                    err = "올라온 서류 어디에도 없는 B/L"
            if err:
                _put(out, r.row_id, column, LEVEL_ERROR, err)
                continue
            originals = doc_values(items.get(r.row_id, []), column) or _ai_originals(cell)
            note = note_reason(cell, originals)
            _put(out, r.row_id, column, LEVEL_NOTE if note else LEVEL_OK, note)
        if edited[r.row_id] & set(DATE_ORDER) and (why := date_order_error(r)):
            for c in DATE_ORDER:
                if c in edited[r.row_id]:
                    _put(out, r.row_id, c, LEVEL_ERROR, why)
    for ids in groups:
        members = [by_id[i] for i in ids if i in by_id]
        if not any(edited[m.row_id] for m in members):
            continue
        by_bl: dict[str, list[HistoryRow]] = {}
        for m in members:
            by_bl.setdefault(_text(m.shipment_key).upper(), []).append(m)
        for bl, same in by_bl.items():
            for column in SAME_PER_BL:
                if not any(column in edited[m.row_id] for m in same):
                    continue
                for m in odd_one_out(same, column):
                    others = sorted({o.text(column) for o in same if o is not m})
                    _put(
                        out,
                        m.row_id,
                        column,
                        LEVEL_ERROR,
                        f"같은 B/L 다른 행은 {', '.join(others)}",
                    )
            for column, want in totals.get(bl, {}).items():
                if not any(column in edited[m.row_id] for m in same):
                    continue
                got = sum(v for m in same if (v := _num(m.text(column))) is not None)
                if abs(got - want) > 1e-6:
                    for m in same:
                        _put(out, m.row_id, column, LEVEL_ERROR, f"합계 {got:g} ≠ PL 합계 {want:g}")
    return out


def check_shipper(shipper_id: str) -> Result:
    """화주의 고친 칸 검사 결과. 고친 칸이 없으면 {}."""
    rows = work_db.list_rows(shipper_id)
    if not any(changed(f) for r in rows for f in r.cells.values()):
        return {}
    docs = work_db_more.list_documents(shipper_id)
    doc_bls = {_text(b).upper() for d, _, _, fb in docs for b in (d.bl_no, fb) if _text(b)}
    by_bl: dict[str, list[ParsedDocument]] = {}
    for d, _, _, fb in docs:
        if key := _text(fb or d.bl_no).upper():
            by_bl.setdefault(key, []).append(d)
    totals = {bl: t for bl, ds in by_bl.items() if (t := pl_totals(ds))}
    groups = [d.row_ids for d in work_db_more.list_declarations(shipper_id)]
    items = {r.row_id: work_db_more.get_mismatches(r.row_id) for r in rows}
    return check_rows(rows, groups, items, doc_bls, totals)
