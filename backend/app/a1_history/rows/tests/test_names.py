"""한글 제품명에 모델명 포함(product_name_with_model): 켜면 붙이고 끄면 뗀다. 담당자 값은 그대로."""

from app.a1_history.rows.names import apply_name_style, style_name
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_NAME_KO, HistoryRow


def test_style_name():
    assert style_name("전기밥솥", "RC-100", True) == "전기밥솥(RC-100)"
    assert style_name("전기밥솥(RC-100)", "RC-100", True) == "전기밥솥(RC-100)"
    assert style_name("전기밥솥(RC-100)", "RC-100", False) == "전기밥솥"
    assert style_name("전기밥솥(RC-100) 부분품", "RC-100", False) == "전기밥솥 부분품"


def test_switch_changes_row_but_keeps_final():
    r = HistoryRow(row_id="r1", shipper_id="T", model="RC-100")
    r.set_ai(C_NAME_KO, "전기밥솥")
    apply_name_style([r], merge_rules({}, {"product_name_with_model": True}, "T"))
    assert r.cells[C_NAME_KO].ai_value == "전기밥솥(RC-100)"
    apply_name_style([r], merge_rules({}, {"product_name_with_model": False}, "T"))
    assert r.cells[C_NAME_KO].ai_value == "전기밥솥"
    r.cells[C_NAME_KO].final_value = "담당자 이름"
    apply_name_style([r], merge_rules({}, {"product_name_with_model": True}, "T"))
    assert r.text(C_NAME_KO) == "담당자 이름"


def test_english_model_tag_matches_korean():
    from app.a1_history.rows.names import style_name_en

    # 앞이 같은 다른 모델(FGSMR)은 떼고 이 행 모델(FGB)만
    assert (
        style_name_en("RICE COOKER(CR-0675FGSMR)", "CR-0675FGB", True) == "RICE COOKER(CR-0675FGB)"
    )
    assert style_name_en("RICE COOKER(CR-0675FGB)", "CR-0675FGB", True) == "RICE COOKER(CR-0675FGB)"
    assert style_name_en("RICE COOKER", "CR-0675FGB", True) == "RICE COOKER(CR-0675FGB)"
    assert style_name_en("SPARE PARTS FOR RICE COOKER(CR-1)", "CR-0675FGB", True) == (
        "SPARE PARTS FOR RICE COOKER(CR-0675FGB)"
    )
    # 낱말 괄호는 모델이 아님
    assert style_name_en("BOWL(WHITE)", "AB-100", True) == "BOWL(WHITE)(AB-100)"
    # 모델을 붙이지 않는 화주: 다른 모델만 뗌
    assert style_name_en("BOWL(XY-200)", "AB-100", False) == "BOWL"
    assert style_name_en("BOWL(AB-100)", "AB-100", False) == "BOWL(AB-100)"
