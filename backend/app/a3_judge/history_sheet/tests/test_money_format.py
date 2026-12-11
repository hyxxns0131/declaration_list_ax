from app.a3_judge.history_sheet.service import _text
from app.core.schema.history import C_PRICE, C_PRICE_USD, HistoryRow


def test_money_two_decimals_with_commas():
    r = HistoryRow(row_id="r", shipper_id="A")
    r.set_ai(C_PRICE, 4668.493846)
    r.set_ai(C_PRICE_USD, 600000)
    assert _text(r, C_PRICE) == "4,668.49"
    assert _text(r, C_PRICE_USD) == "600,000.00"
