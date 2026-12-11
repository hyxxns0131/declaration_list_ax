"""같은 B/L·같은 모델 중 금액 0인 줄은 비고에 '부분품 추정 · 확인 필요'(12/11)."""

from app.a3_judge.pipeline.judge_row import PART_GUESS, _part_guess_note
from app.core.schema.history import C_BL, C_NOTE, C_PRICE, HistoryRow


def _row(rid: str, price: float, bl: str = "BL1") -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A", model="CAF-1")
    r.set_ai(C_BL, bl)
    r.set_ai(C_PRICE, price)
    return r


def test_zero_price_same_model_noted():
    main, zero = _row("m", 235485), _row("z", 0)
    _part_guess_note(zero, [main, zero])
    _part_guess_note(zero, [main, zero])  # 두 번 돌려도 한 줄
    assert str(zero.text(C_NOTE)).count(PART_GUESS) == 1
    assert "⚠️" not in zero.text(C_NOTE)
    _part_guess_note(main, [main, zero])
    assert PART_GUESS not in main.text(C_NOTE)


def test_other_bl_not_noted():
    main, zero = _row("m", 100, "BL1"), _row("z", 0, "BL2")
    _part_guess_note(zero, [main, zero])
    assert PART_GUESS not in zero.text(C_NOTE)
