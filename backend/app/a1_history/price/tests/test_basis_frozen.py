"""환율 기준일 고정(12/11 SAMC 회의): 신고일 주 → 없으면 처음 읽은 주로 고정, 같은 신고건은 같은 기준일."""

from datetime import date

from app.a1_history.price import service as price
from app.core.schema.history import C_CURRENCY, C_PRICE, C_PRICE_USD, HistoryRow

RATES = {
    date(2026, 11, 29): {"USD": {"rate": 1340.0, "unit": 1}, "CNY": {"rate": 201.0, "unit": 1}},
    date(2026, 12, 6): {"USD": {"rate": 1330.0, "unit": 1}, "CNY": {"rate": 199.0, "unit": 1}},
}


def _fake_rates(d):
    from app.core import fx

    return RATES[fx.week_start(d)], "cache"


def _row(rid: str, decl: str = "D1") -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A", model=rid, declaration_id=decl)
    r.set_ai(C_PRICE, 1000.0)
    r.set_ai(C_CURRENCY, "CNY")
    return r


class _Day(date):
    today_value = date(2026, 12, 1)

    @classmethod
    def today(cls):
        return cls.today_value


def test_frozen_after_first_read(monkeypatch):
    monkeypatch.setattr(price.fx, "get_rates", _fake_rates)
    monkeypatch.setattr(price, "date", _Day)
    r = _row("r1")
    price.fill_prices([r])
    first = r.val(C_PRICE_USD)
    assert r.val(price.C_CUR_RATE) == 201.0
    _Day.today_value = date(2026, 12, 8)  # 다음 주에 새로고침
    price.fill_prices([r])
    assert r.val(price.C_CUR_RATE) == 201.0 and r.val(C_PRICE_USD) == first
    _Day.today_value = date(2026, 12, 1)


def test_decl_date_wins_and_group_shares(monkeypatch):
    monkeypatch.setattr(price.fx, "get_rates", _fake_rates)
    monkeypatch.setattr(price, "date", _Day)
    a, b = _row("a"), _row("b")
    price.fill_prices([a, b])
    a.set_ai(price.C_DECL_DATE, "2026-12-09")
    price.fill_prices([a, b])
    assert a.val(price.C_CUR_RATE) == 199.0
    assert b.val(price.C_CUR_RATE) == 199.0  # 같은 신고건은 같은 기준일
