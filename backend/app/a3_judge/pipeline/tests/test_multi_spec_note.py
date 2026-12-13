from app.a3_judge.pipeline.judge_row import _multi_spec_note


def test_multi_spec_note():
    n = _multi_spec_note(
        "깊이 2.5cm 이상 / 깊이 2.5cm 미만",
        "성적서: 실적 1 제품명 속 이름의 검체 BOWL(깊이 2.5cm 이상), SPOON(깊이 2.5cm 미만)",
    )
    assert n and n.startswith("재질 구분 2가지") and "SPOON(깊이 2.5cm 미만)" in n
    assert _multi_spec_note("깊이 2.5cm 이상", "x") is None
