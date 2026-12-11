"""부분품 행은 이름에 '부분품'·'SPARE PARTS'가 보인다(12/11)."""

from app.a3_judge.pipeline.judge_row import _mark_part_names
from app.core.schema.history import C_NAME_EN, C_NAME_KO, HistoryRow


def _row(ko: str, en: str, part: bool = True) -> HistoryRow:
    r = HistoryRow(
        row_id="r", shipper_id="A", model="ABC-100", is_part=part,
        part_lines=["INNER POT x1"] if part else [],
    )  # fmt: skip
    r.set_ai(C_NAME_KO, ko)
    r.set_ai(C_NAME_EN, en)
    return r


def test_part_names_marked():
    r = _row("전기밥솥", "RICE COOKER")
    _mark_part_names(r)
    assert r.text(C_NAME_KO) == "전기밥솥 부분품"
    assert r.text(C_NAME_EN) == "SPARE PARTS FOR RICE COOKER"


def test_already_marked_and_main_rows_unchanged():
    r = _row("전기밥솥 부분품", "SPARE PARTS FOR RICE COOKER")
    _mark_part_names(r)
    assert r.text(C_NAME_KO) == "전기밥솥 부분품"
    m = _row("전기밥솥", "RICE COOKER", part=False)
    _mark_part_names(m)
    assert m.text(C_NAME_KO) == "전기밥솥"


def test_person_value_kept():
    r = _row("전기밥솥", "RICE COOKER")
    r.cells[C_NAME_KO].final_value = "내솥"
    _mark_part_names(r)
    assert r.text(C_NAME_KO) == "내솥"


def test_model_tag_before_part_word():
    from app.a1_history.rows.names import style_name

    assert style_name("전기밥솥 부분품", "CR-0675FW", True) == "전기밥솥(CR-0675FW) 부분품"
    assert (
        style_name("전기밥솥(CR-0675FW) 부분품", "CR-0675FW", True) == "전기밥솥(CR-0675FW) 부분품"
    )
    assert style_name("전기밥솥(CR-0675FW) 부분품", "CR-0675FW", False) == "전기밥솥 부분품"


def test_uncertain_part_not_marked():
    r = HistoryRow(row_id="r", shipper_id="A", model="ABC-100", is_part=True)
    r.set_ai(C_NAME_KO, "전기밥솥")
    _mark_part_names(r)
    assert r.text(C_NAME_KO) == "전기밥솥"
