"""재질 구분 칸 읽기·정리 (RULES 11-5 적는 법). 가상 값."""

from app.a3_judge.spec_class.parse import canonical, missing_inputs, parse_spec, same_spec


def test_parse_examples_from_rules():
    s = parse_spec("깊이 3cm, 용량 1.2L")
    assert (s.depth_cm, s.volume_ml, s.flat, s.heat) == (3.0, 1200.0, None, None)
    assert parse_spec("평판(액체 못 채움)").flat is True
    s = parse_spec("용량 800mL, 가열조리용")
    assert (s.volume_ml, s.heat) == (800.0, True)


def test_units_order_and_spaces():
    """순서·단위가 달라도 같은 값: 30mm = 3cm, 1200ml = 1.2L."""
    assert canonical("용량 1200ml 깊이 30mm") == "깊이 3cm, 용량 1.2L"
    assert same_spec("깊이 3cm, 용량 1.2L", "용량1.2ℓ,깊이 3 cm")
    assert not same_spec("깊이 3cm, 용량 1.2L", "깊이 2cm, 용량 1.2L")


def test_heat_words():
    assert (
        parse_spec("전자레인지용, 용량 500mL").heat is True
    )  # 직화·오븐·전자레인지·열탕 = 가열조리용
    assert parse_spec("가열조리용 이외").heat is False


def test_missing_inputs():
    assert missing_inputs(parse_spec("깊이 3cm")) == ["용량"]
    assert missing_inputs(parse_spec("평판")) == []
    assert missing_inputs(parse_spec("가열조리용")) == ["깊이(또는 평판)", "용량"]


def test_unreadable_text_kept():
    assert canonical("  잘   모름 ") == "잘 모름"


def test_depth_compare_words():
    """12/07: '이상'·'미만'을 구분하고 '액체를 채웠을 때' 같은 앞말은 무시."""
    from app.a3_judge.spec_class.parse import canonical, same_spec

    assert canonical("액체를 채웠을 때 깊이 2.5 cm 이상") == "깊이 2.5cm 이상"
    assert same_spec("액체를 채웠을 때 깊이 2.5 cm 이상", "깊이 2.5cm 이상")
    assert not same_spec("깊이 2.5cm 이상", "깊이 2.5cm 미만")
    assert (
        canonical("깊이 2.5cm 이상, 용량 600mL 이상 3L 미만")
        == "깊이 2.5cm 이상, 용량 600mL 이상 3L 미만"
    )


def test_volume_not_asked_when_table_depth_rows_have_no_volume():
    """12/08: 유리제 깊이 2.5cm 미만은 면적당 기준 → 용량 입력 필요를 띄우지 않음. 2.5 이상은 용량으로 나뉘어 계속 묻는다."""
    from app.a3_judge.spec_class.classify import judge_spec

    table = {
        "유리제": [
            {"label": "a", "depth_max_cm": 2.5},
            {"label": "b", "depth_min_cm": 2.5, "volume_max_ml": 600},
            {"label": "c", "depth_min_cm": 2.5, "volume_min_ml": 600},
        ]
    }
    low = judge_spec(["무착색유리제(가열조리용)"], "깊이 2.5cm 미만, 가열조리용", table)
    assert "용량" not in low.missing and "용량" not in low.note
    high = judge_spec(["무착색유리제(가열조리용)"], "깊이 2.5cm 이상, 가열조리용", table)
    assert "용량" in high.missing
    assert "용량" in judge_spec(["무착색유리제(가열조리용)"], "깊이 2.5cm 미만", None).missing
