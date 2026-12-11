"""영문명이 비면 같은 한글명 이력의 영문명을 후보로(12/11)."""

from app.a3_judge.pipeline.judge_row import _en_from_same_ko
from app.core.schema.history import C_NAME_EN, C_NAME_KO, HistoryRow


def _row(rid: str, model: str, ko: str, en: str) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A", model=model)
    r.set_ai(C_NAME_KO, ko)
    if en:
        r.set_ai(C_NAME_EN, en)
    return r


def test_fills_from_same_ko():
    past = _row("p", "OLD-100", "에어프라이어(OLD-100)", "AIR FRYER(OLD-100)")
    r = _row("r", "NEW-200", "에어프라이어", "")
    _en_from_same_ko(r, [past])
    assert r.text(C_NAME_EN) == "AIR FRYER"
    assert r.cells[C_NAME_EN].flag == "need_check"


def test_keeps_existing_and_other_names():
    past = _row("p", "OLD-100", "에어프라이어", "AIR FRYER")
    r = _row("r", "NEW-200", "에어프라이어", "FRYER X")
    _en_from_same_ko(r, [past])
    assert r.text(C_NAME_EN) == "FRYER X"
    o = _row("o", "NEW-300", "전기밥솥", "")
    _en_from_same_ko(o, [past])
    assert o.text(C_NAME_EN) == ""
