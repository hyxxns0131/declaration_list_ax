"""가격(USD) = 가격(수출국) × CI 통화 환율 ÷ USD 환율. 담당: KHS [재사용] A1-7 (기존 fill_new_columns)

- 신고일(검역 신고일자)이 속한 주의 관세환율. 신고일이 없으면 처음 읽은 주로 고정하고 새로고침해도 바꾸지 않는다
  (12/11 SAMC 회의, LSY·PM 임시 권한). 같은 신고건은 같은 기준일. 근거에 기준일·출처(live·cache·mock)를 적는다.
- 가격(USD)은 계산 칸: 직접 입력 금지(PATCH에서 거절).
- 환율을 못 구하면 칸을 비우고 '확인 필요: 관세환율 조회 실패'.
"""

from datetime import date

from app.core import fx
from app.core.schema.fields import Evidence
from app.core.schema.history import C_CURRENCY, C_PRICE, C_PRICE_USD, HistoryRow

C_USD_RATE = "USD 환율"
C_CUR_RATE = "CI 통화 환율"
C_DECL_DATE = "검역 신고일자"


def apply_price(
    row: HistoryRow, rates: fx.Rates, source: str, basis: date, basis_label: str
) -> None:
    """순수 함수: 환율표로 행의 환율·가격(USD) 칸을 채운다."""
    amount = row.val(C_PRICE)
    try:
        amount_f = float(str(amount).replace(",", "")) if amount not in (None, "") else None
    except ValueError:
        amount_f = None
    cur = (row.text(C_CURRENCY) or "").upper()
    if amount_f is None or not cur:
        row.set_ai(C_PRICE_USD, None)
        return
    note = f"관세환율 {basis:%Y.%m.%d} 주({basis_label}, {source or '없음'})"
    ev = [Evidence(source="FX", ref=basis.isoformat(), note=note)]
    usd = rates.get("USD")
    if usd:
        row.set_ai(C_USD_RATE, usd["rate"], ev)
    if cur in rates:
        row.set_ai(C_CUR_RATE, rates[cur]["rate"] / rates[cur]["unit"], ev)
    elif cur == "USD":
        row.set_ai(C_CUR_RATE, usd["rate"] if usd else None, ev)
    value, why = fx.convert_to_usd(amount_f, cur, rates)
    if value is None and cur == "USD":
        value, why = round(amount_f, 2), ""
    if value is None:
        row.set_ai(
            C_PRICE_USD,
            None,
            ev,
            flag="need_check",
            memo=f"확인 필요: {why or '관세환율 조회 실패'}",
        )
        return
    formula = f"{amount_f:g} × {cur} 환율 ÷ USD 환율" if cur != "USD" else "CI 통화가 USD라 그대로"
    row.set_ai(
        C_PRICE_USD,
        value,
        [Evidence(source="FX", ref=basis.isoformat(), note=f"{formula} — {note}")],
    )


FROZEN_LABEL = "처음 읽은 주로 고정"


def _frozen(row: HistoryRow) -> date | None:
    """이미 넣은 환율의 기준일(USD 환율 칸 근거 ref). 없으면 None."""
    for col in (C_USD_RATE, C_CUR_RATE, C_PRICE_USD):
        cell = row.cells.get(col)
        for e in cell.evidence if cell else []:
            if e.source == "FX" and (d := fx.to_date(e.ref)):
                return d
    return None


def basis_date(row: HistoryRow) -> tuple[date, str]:
    """환율 기준일(12/11 SAMC 회의: 담당자 파일은 신고건마다 그 신고일 주 환율, 새로고침해도 안 바뀜).
    ① 검역 신고일자 → ② 이미 넣은 환율의 기준일(처음 읽은 주로 고정) → ③ 처음이면 오늘."""
    d = fx.to_date(row.val(C_DECL_DATE))
    if d:
        return d, "신고일"
    if f := _frozen(row):
        return f, FROZEN_LABEL
    return date.today(), "신고일 없음: 처음 읽은 날 기준"


def _group_basis(rows: list[HistoryRow]) -> dict[str, tuple[date, str]]:
    """같은 신고건은 같은 기준일: 신고일이 있는 행의 가장 늦은 신고일 → 없으면 고정된 기준일 중 가장 이른 날."""
    by_decl: dict[str, list[HistoryRow]] = {}
    for r in rows:
        if r.declaration_id:
            by_decl.setdefault(r.declaration_id, []).append(r)
    out: dict[str, tuple[date, str]] = {}
    for did, rs in by_decl.items():
        decl = [d for r in rs if (d := fx.to_date(r.val(C_DECL_DATE)))]
        if decl:
            out[did] = (max(decl), "신고일(같은 신고건)")
            continue
        frozen = [d for r in rs if (d := _frozen(r))]
        if frozen:
            out[did] = (min(frozen), FROZEN_LABEL)
    return out


def fill_prices(rows: list[HistoryRow]) -> None:
    """행마다 기준 주의 환율을 구해 채운다(같은 주는 캐시). 기준일은 basis_date·같은 신고건 기준."""
    cache: dict[str, tuple[fx.Rates, str]] = {}
    group = _group_basis(rows)
    for row in rows:
        if row.locked:
            continue
        d, label = basis_date(row)
        if label != "신고일" and row.declaration_id in group:
            d, label = group[row.declaration_id]
        key = fx.week_start(d).isoformat()
        if key not in cache:
            cache[key] = fx.get_rates(d)
        rates, src = cache[key]
        apply_price(row, rates, src, d, label)
