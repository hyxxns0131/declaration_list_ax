"""현품 사진 안내(LSY 12/03): 화주 설정 사진 받는 방식·색상 사진 필수 제품. 가상 값만."""

from app.a3_judge.rule_check.photo_rule import check_photo, color_targets, is_color_target


def _run(**kw):
    base = dict(
        mode="reuse",
        has_photo=False,
        color_required=False,
        color_products="",
        model="RC-100",
        name_ko="전기밥솥(RC-100)",
        name_en="RICE COOKER",
    )
    base.update(kw)
    return check_photo(**base)


def test_per_declaration_needs_photo_reuse_does_not():
    assert "현품 사진 추가 필요" in (_run(mode="per_declaration")["사진"] or "")
    assert _run(mode="per_declaration", has_photo=True)["사진"] is None
    assert _run(mode="reuse")["사진"] is None


def test_color_target_matching_ignores_space_and_case():
    t = color_targets("rc 100\n유리 볼\n가")  # '가'는 너무 짧아 버림
    assert t == ["RC100", "유리볼"]
    assert is_color_target(t, "RC-100", "", "")
    assert is_color_target(t, "", "유리볼 세트", "")
    assert not is_color_target(t, "RC-200", "전기밥솥", "")


def test_color_messages():
    on = dict(color_required=True, color_products="RC-100")
    assert "색상 확인 사진 추가 필요" in _run(mode="per_declaration", **on)["색상 사진"]
    assert "검토 필요" in _run(mode="per_declaration", has_photo=True, **on)["색상 사진"]
    assert "기존 사진" in _run(mode="reuse", **on)["색상 사진"]
    assert _run(mode="reuse", color_required=True, color_products="")["색상 사진"] is None
    assert _run(mode="reuse", color_required=False, color_products="RC-100")["색상 사진"] is None
