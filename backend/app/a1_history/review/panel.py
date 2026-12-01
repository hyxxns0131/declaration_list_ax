"""② 서류 검수 패널 = 1차 확인 화면(HS 요청 12/01). 서류에서 읽은 값을 서류별로 나란히, 4묶음으로. 담당: KHS [개선]

묶음: 선적 기본 · 제조사 · 품목(이 행) · 합계·대조. 열: 인보이스 | 패킹리스트 | B/L | 원산지증명서 | 유니패스 | 완성된 리스트.
- 서류 대조 항목(mismatches)이 있는 줄은 그 상태(일치·다름·해결됨·참고·비어 있음)를 그대로 쓰고, 고르기(②)도 그 항목으로 한다.
- 대조 항목이 없는 줄은 값끼리 비교해 일치 / 참고(서로 다름 — 고를 것 아님) / 값 없음.
- 값은 읽기만 한다(저장 없음). 화주명은 응답 미들웨어가 가린다.
"""

from app.a1_history.crosscheck.service import (
    CI_TOTAL_ITEM,
    STATUS_BAD,
    STATUS_DONE,
    STATUS_EMPTY,
    STATUS_OK,
    STATUS_REF,
    _different,
    _lines_for,
    _num,
    _pcs,
    _sum,
    unipass_vessel,
)
from app.core.schema.document import ParsedDocument
from app.core.schema.history import (
    C_BL,
    C_CARTONS,
    C_CURRENCY,
    C_MAKER,
    C_NAME_EN,
    C_NET,
    C_PRICE,
    C_QTY,
    C_VESSEL,
    HistoryRow,
)

COLS = ("CI", "PL", "BL", "CO", "UNIPASS", "LIST")
DOC_TYPES = ("CI", "PL", "BL", "CO")
# 대조 상태 → 화면 글자(일치 / 다름 / 해결됨 / 참고 / 값 없음)
STATE_TEXT = {
    STATUS_OK: "일치",
    STATUS_BAD: "다름",
    STATUS_DONE: "해결됨",
    STATUS_REF: "참고",
    STATUS_EMPTY: "값 없음",
}


def _latest(docs: list[ParsedDocument], t: str) -> ParsedDocument | None:
    return next((d for d in reversed(docs) if d.doc_type == t), None)


def _unipass(row: HistoryRow, col: str) -> object:
    """유니패스에서 온 칸 값(근거가 UNIPASS일 때만)."""
    cell = row.cells.get(col)
    if not cell or not any(e.source == "UNIPASS" for e in cell.evidence):
        return None
    return cell.ai_value


def _blank(v: object) -> bool:
    return v is None or (isinstance(v, str) and not v.strip())


def _line(label: str, values: dict, item: dict | None = None) -> dict:
    vals = {c: values.get(c) for c in COLS}
    if item is not None:
        status = STATE_TEXT.get(
            item.get("status") or "", "다름" if item.get("different") else "일치"
        )
        return {"label": label, "values": vals, "item": item["item"], "status": status}
    docs = [v for c, v in vals.items() if c != "LIST" and not _blank(v)]
    if not docs:
        status = "값 없음"
    elif _different(docs):
        status = (
            "참고"  # 서로 다르지만 대조 항목이 아님(검역이력에 쓰지 않거나 기준 값이 따로 있음)
        )
    else:
        status = "일치"
    return {"label": label, "values": vals, "item": None, "status": status}


SRC_TEXT = {
    "CI": "인보이스",
    "PL": "패킹리스트",
    "BL": "B/L",
    "CO": "원산지증명서",
    "UNIPASS": "유니패스",
    "HISTORY": "이력",
    "IMPORT_DECL": "2번 탭",
    "TEST_REPORT": "2번 탭",
    "RULE": "규칙",
    "FX": "환율 계산",
}
# 패널 줄 → 검역 리스트 칸(최종 값을 보여 줄 칸). 없으면 '리스트에 안 씀'
LIST_COL = {
    "B/L 번호": C_BL,
    "선적일(B/L)": "선적일",
    "모선": C_VESSEL,
    "선적항": "선적항 코드",
    "도착항": "도착항 코드",
    "입항일": "입항일",
    "반입일": "반입일",
    "통화": C_CURRENCY,
    "제조사 이름": C_MAKER,
    "모델": "모델",
    "품명": C_NAME_EN,
    "입수(전체 개수)": C_QTY,
    "카톤 수": C_CARTONS,
    "순중량(kg)": C_NET,
}


def final_of(row: HistoryRow, label: str, line: dict) -> dict:
    """최종 값(검역 리스트에 들어가는 값)과 근거 한 마디: 서류 일치 / ○○에서 채택 / 사람이 고름 / 값 없음 (HS 12/01)."""
    col = LIST_COL.get(label) or (C_PRICE if label.startswith("금액") else None)
    if col is None:
        return {"value": None, "why": "리스트에 안 씀"}
    cell = row.cells.get(col)
    value = cell.value if cell else (row.model or None if col == "모델" else None)
    if cell is not None and cell.final_value is not None:
        picked = next((e.ref for e in cell.evidence if e.source == "MANUAL"), "")
        src = SRC_TEXT.get(picked, "")
        return {"value": value, "why": f"사람이 고름({src})" if src else "사람이 고름"}
    if _blank(value):
        return {"value": None, "why": "값 없음"}
    if col == "모델":
        return {"value": value, "why": "서류 일치" if line["status"] == "일치" else "서류"}
    src = next((e.source for e in (cell.evidence if cell else [])), "")
    agree = sum(1 for c in DOC_TYPES if not _blank(line["values"].get(c)))
    if src in DOC_TYPES and line["status"] == "일치" and agree > 1:
        return {"value": value, "why": "서류 일치"}
    name = SRC_TEXT.get(src)
    return {"value": value, "why": f"{name}에서 채택" if name else "근거 확인"}


def sections(
    row: HistoryRow, docs: list[ParsedDocument], bl_rows: list[HistoryRow], items: list[dict]
) -> list[dict]:
    """[{title, rows: [{label, values: {CI,PL,BL,CO,UNIPASS,LIST}, item, status}]}]. 다름이 묶음 맨 위."""
    d = {t: _latest(docs, t) for t in DOC_TYPES}
    by_item = {it["item"]: it for it in items}
    amount_item = next((it for it in items if it["item"].startswith("금액")), None)

    def head(attr: str, types: tuple[str, ...] = DOC_TYPES) -> dict:
        return {t: (getattr(d[t], attr) or None) if d[t] else None for t in types}

    lines = {t: _lines_for(row, d[t], bl_rows) for t in ("CI", "PL", "BL")}

    def per_line(fn) -> dict:
        return {t: (fn(ls) if ls else None) for t, ls in lines.items()}

    def first(attr: str):
        return lambda ls: getattr(ls[0], attr) or None

    cur = (d["CI"].currency if d["CI"] else "") or ""
    basic = [
        _line(
            "B/L 번호", {**head("bl_no"), "LIST": row.text(C_BL) or None}, by_item.get("B/L 번호")
        ),
        _line("인보이스 번호", head("invoice_no"), by_item.get("인보이스 번호")),
        _line("인보이스 날짜", head("doc_date", ("CI", "PL", "CO")), by_item.get("서류 날짜")),
        _line(
            "선적일(B/L)", {"BL": d["BL"].doc_date if d["BL"] else None, "LIST": row.val("선적일")}
        ),
        _line(
            "모선",
            {**head("vessel"), "UNIPASS": unipass_vessel(row), "LIST": row.text(C_VESSEL) or None},
            by_item.get("모선"),
        ),
        _line("선적항", {"UNIPASS": _unipass(row, "선적항 코드"), "LIST": row.val("선적항 코드")}),
        _line("도착항", {"UNIPASS": _unipass(row, "도착항 코드"), "LIST": row.val("도착항 코드")}),
        _line("입항일", {"UNIPASS": _unipass(row, "입항일"), "LIST": row.val("입항일")}),
        _line("반입일", {"UNIPASS": _unipass(row, "반입일"), "LIST": row.val("반입일")}),
        _line("통화", {**head("currency"), "LIST": row.val(C_CURRENCY)}, by_item.get("통화")),
    ]
    maker = [
        _line(
            "제조사 이름",
            {**head("manufacturer_name"), "LIST": row.val(C_MAKER)},
            by_item.get("제조사"),
        ),
        _line("제조사 주소", head("manufacturer_address")),
    ]
    product = [
        _line("모델", {**per_line(first("model")), "LIST": row.model or None}, by_item.get("모델")),
        _line("품명", {**per_line(first("description")), "LIST": row.val(C_NAME_EN)}),
        _line("입수(전체 개수)", {**per_line(_pcs), "LIST": row.val(C_QTY)}, by_item.get("입수")),
        _line(
            "카톤당 수량(참고)",  # 리스트·품목사항에 쓰지 않음(입수 = 전체 개수, 수량 = 카톤 수). 할 일 아님
            per_line(lambda ls: ls[0].qty_per_carton if len(ls) == 1 else None),
        ),
        _line(
            "카톤 수",
            {**per_line(lambda ls: _sum(ls, "cartons")), "LIST": row.val(C_CARTONS)},
            by_item.get("카톤 수"),
        ),
        _line(
            "순중량(kg)",
            {**per_line(lambda ls: _sum(ls, "net_kg")), "LIST": row.val(C_NET)},
            by_item.get("순중량"),
        ),
        _line(
            f"금액({cur})" if cur else "금액",
            {**per_line(lambda ls: _sum(ls, "amount")), "LIST": row.val(C_PRICE)},
            amount_item,
        ),
    ]
    totals = [
        _line(
            "인보이스 금액 합계",
            {"CI": d["CI"].total_amount if d["CI"] else None},
            by_item.get(CI_TOTAL_ITEM),
        ),
        _line(
            "포장 수(카톤)", head("total_cartons", ("CI", "PL", "BL")), by_item.get("총 포장 수")
        ),
        _line("총중량(kg)", head("total_gross_kg", ("CI", "PL", "BL")), by_item.get("총중량")),
        _line(
            "순중량 합계(kg)",
            {
                t: (_sum(d[t].lines, "net_kg") if d[t] and d[t].lines else None)
                for t in ("CI", "PL")
            },
        ),
    ]
    # 반입 수량(유니패스 반입신고) ↔ B/L 포장 수: 참고만(고를 것 아님). 비고 '반입 수량: B/L과 다름'과 같은 근거(12/01)
    arrival = None
    if row.shipment_key:
        try:
            from app.core.unipass.client import get_cargo

            cargo = get_cargo(row.shipment_key)  # 저장된 조회 결과(캐시)
            arrival = _num(cargo.arrival_packages) if cargo else None
        except Exception:  # noqa: BLE001 — 유니패스 오류여도 패널은 뜬다
            arrival = None
    totals.append(
        _line(
            "반입 수량(유니패스) ↔ B/L 포장 수",
            {"UNIPASS": arrival, "BL": d["BL"].total_cartons if d["BL"] else None},
        )
    )
    out = []
    for title, rows in (
        ("선적 기본", basic),
        ("제조사", maker),
        ("품목", product),
        ("합계·대조", totals),
    ):
        for x in rows:
            x["final"] = final_of(row, x["label"], x)
        rows.sort(
            key=lambda x: 0 if x["status"] == "다름" else 1
        )  # 다름을 묶음 맨 위로(나머지 순서 유지)
        out.append({"title": title, "rows": rows})
    return out
