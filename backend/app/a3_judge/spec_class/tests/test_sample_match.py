from app.a3_judge.spec_class.judge_report import SampleTest, SpecResult
from app.a3_judge.spec_class.sample_match import label_parts, pick


def s(part="", model="", mat="유리제"):
    return SampleTest(material=mat, part=part, model=model)


def test_other_product_sample_dropped():
    p = pick([s("본체", "AB-100"), s("본체", "ZZ-9")], "AB-100", False, [], "")
    assert [x.model for x in p.samples] == ["AB-100"]
    assert p.dropped_models == ["ZZ-9"]


def test_unknown_model_kept():
    p = pick([s("본체", ""), s("뚜껑", "")], "AB-100", False, [], "")
    assert len(p.samples) == 2


def test_part_row_uses_part_samples_only():
    p = pick([s("본체"), s("내솥 코팅")], "AB-100", True, ["AB-100-1 내솥"], "")
    assert [x.part for x in p.samples] == ["내솥 코팅"] and p.by_part


def test_part_row_no_match_needs_input():
    p = pick([s("본체")], "AB-100", True, ["패킹"], "")
    assert p.samples and p.note


def test_non_set_row_other_models_kept():
    p = pick([s("컵", "밥솥"), s("접시", "주전자")], "AB-100", False, [], "RICE COOKER")
    assert len(p.samples) == 2 and not p.note


def test_set_row_all_other_models():
    p = pick([s("컵", "C-1"), s("접시", "D-2")], "SET-9", False, [], "SET OF 2")
    assert not p.samples and "행 나누기 필요" in p.note


def test_label_parts_only_when_values_differ():
    a = SpecResult(material="유리제", value="깊이 2.5cm 이상", part="본체")
    b = SpecResult(material="유리제", value="깊이 2.5cm 미만", part="뚜껑")
    assert label_parts([a, b]) == "본체: 깊이 2.5cm 이상 / 뚜껑: 깊이 2.5cm 미만"
    assert label_parts([a, a]) == ""
