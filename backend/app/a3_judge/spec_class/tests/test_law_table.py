"""공전 원문 글자 → 재질 구분 조건 표(12/04 LSY). 실제 법령자료 글자 모양('|' 칸, 합친 칸 생략)으로."""

from app.a3_judge.spec_class.law_table import parse_law_table
from app.a3_judge.spec_class.parse import parse_spec
from app.a3_judge.spec_class.tables import lookup

TEXT = (
    "Ⅴ. 재질별 규격 > 7. 유리제, 도자기제, 법랑 및 옹기류 가. 유리제 | 구 분 | 납 | 카드뮴 | "
    "| 액체를 채웠을 때 깊이가 2.5 cm 이상인 경우 | 가열조리용 | 0.5 mg/L 이하 | 0.05 mg/L 이하 | "
    "| 가열 조리용 이외 | 용량 600 mL 미만 | 1.5 mg/L 이하 | 0.5 mg/L 이하 | "
    "| 용량 600 mL 이상 3 L 미만 | 0.75 mg/L 이하 | 0.25 mg/L 이하 | "
    "| 용량 3 L 이상 | 0.5 mg/L 이하 | 0.25 mg/L 이하 | "
    "| 액체를 채울 수 없거나 액체를 채웠을 때 깊이가 2.5 cm 미만인 경우 | 8 ㎍/㎠ 이하 | 0.7 ㎍/㎠ 이하 | "
    "나. 도자기제·옹기류 | 구 분 | 납 | 카드뮴 | 비소 | "
    "| 액체를 채웠을 때 깊이가 2.5 cm 이상인 경우 | 가열조리용 | 0.5 mg/L 이하 | 0.05 mg/L 이하 | 0.2 mg/L 이하 | "
    "| 8. 전분제 | 끝"
)


def test_glass_rows_from_law_text():
    t = parse_law_table(TEXT)
    assert len(t["유리제"]) == 6 and set(t) == {"유리제", "도자기제", "옹기류"}
    label, memo = lookup("유리제", parse_spec("깊이 3cm, 용량 1.2L, 가열조리용 이외"), t)
    assert label and "600 mL 이상 3 L 미만" in label
    label, _ = lookup("유리제", parse_spec("깊이 3cm, 가열조리용"), t)
    assert label and label.endswith("가열조리용")
    label, _ = lookup("유리제", parse_spec("평판(액체 못 채움)"), t)
    assert label and "채울 수 없거나" in label


def test_no_table_in_text():
    assert parse_law_table("관계없는 글") == {}


def test_source_label_notice_number() -> None:
    from app.a3_judge.spec_class.law_table import source_label

    body = "기구 및 용기·포장의 기준 및 규격 (식품의약품안전처 고시 제2026 - 72호)\n가. 유리제 | 구분 | 납"
    assert source_label(body, {"doc_no": "03", "title": "공전"}) == "공전 구분 표(제2026-72호)"
    assert "03" in source_label("가. 유리제 | 구분", {"doc_no": "03", "title": "공전"})


def test_depth_from_lead_unit():
    """성적서 납·카드뮴 단위 → 공전 표에서 그 단위 행의 깊이(12/07)."""
    from app.a3_judge.pipeline.judge_row import unit_conditions
    from app.a3_judge.spec_class.law_table import depth_for_unit, unit_kind

    t = parse_law_table(TEXT)
    assert unit_kind("µg/cm2") == "area" and unit_kind("mg/L") == "volume"
    assert depth_for_unit("유리제", "area", t) == "깊이 2.5cm 미만"
    assert depth_for_unit("유리제", "volume", t, heat=True) == "깊이 2.5cm 이상"
    mats = ["무착색유리제(가열조리용)"]
    assert unit_conditions("바스켓 전면 [단위 µg/cm2]", mats, t) == ["깊이 2.5cm 미만"]
    assert unit_conditions("바스켓 전면", mats, t) == []


def test_spec_from_test_limits():
    """성적서 기준 수치(납·카드뮴)와 같은 공전 표 행 → 용량 구간까지(12/07)."""
    from app.a3_judge.pipeline.judge_row import unit_conditions
    from app.a3_judge.spec_class.law_table import spec_for_test

    t = parse_law_table(TEXT)
    assert spec_for_test("유리제", "area", t, True, {"납": 8, "카드뮴": 0.7}) == "깊이 2.5cm 미만"
    assert (
        spec_for_test("유리제", "volume", t, False, {"납": 0.75, "카드뮴": 0.25})
        == "깊이 2.5cm 이상, 용량 600mL 이상 3L 미만"
    )
    assert (
        spec_for_test("유리제", "volume", t, None, {"납": 0.5}) == "깊이 2.5cm 이상"
    )  # 겹치면 깊이만
    mats = ["유리제"]
    assert unit_conditions("컵 [단위 mg/L | 납 1.5 | 카드뮴 0.5]", mats, t) == [
        "깊이 2.5cm 이상, 용량 600mL 미만"
    ]


def test_lookup_with_compare_words():
    from app.a3_judge.spec_class.parse import parse_spec

    t = parse_law_table(TEXT)
    label, _ = lookup("유리제", parse_spec("깊이 2.5cm 미만"), t)
    assert label and "미만" in label
    label, _ = lookup("유리제", parse_spec("깊이 2.5cm 이상, 가열조리용"), t)
    assert label and label.endswith("가열조리용")


def test_spec_options_dropdown():
    """드롭다운 목록: 공전 표 행마다 칸에 넣을 글자. 다시 읽으면 같은 구분으로 비교된다(12/07)."""
    from app.a3_judge.spec_class.law_table import spec_options
    from app.a3_judge.spec_class.parse import canonical

    opts = spec_options(parse_law_table(TEXT))
    values = [o["value"] for o in opts if o["family"] == "유리제"]
    assert "깊이 2.5cm 이상, 가열조리용" in values
    assert "깊이 2.5cm 이상, 용량 600mL 이상 3L 미만, 가열조리용 이외" in values
    assert "깊이 2.5cm 미만" in values and "평판(액체 못 채움)" in values
    assert all(canonical(v) == v for v in values)
