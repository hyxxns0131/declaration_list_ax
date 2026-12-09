"""재질 구분 판정 그림(12/08 담당자와 정함) — 갈래마다 하나 이상. 표 숫자는 시험용 가상 값(법령 수치 아님)."""

from app.a3_judge.spec_class.judge_report import (
    DETAIL,
    HUMAN,
    OK,
    SUSPECT,
    SampleTest,
    combine,
    judge_report,
    judge_sample,
    parse_tag,
)

AREA, VOL = "area", "volume"
TABLE = {
    "유리제": [
        {"depth_max_cm": 2.5, "unit": AREA, "limits": {"납": 8.0, "카드뮴": 0.7}, "label": "얕은"},
        {
            "depth_min_cm": 2.5,
            "heat": False,
            "volume_max_ml": 600,
            "unit": VOL,
            "limits": {"납": 1.5, "카드뮴": 0.5},
        },
        {
            "depth_min_cm": 2.5,
            "heat": False,
            "volume_min_ml": 600,
            "unit": VOL,
            "limits": {"납": 0.75, "카드뮴": 0.25},
        },
        {"depth_min_cm": 2.5, "heat": True, "unit": VOL, "limits": {"납": 0.5, "카드뮴": 0.05}},
    ],
    "도자기제": [
        {"depth_max_cm": 2.5, "unit": AREA, "limits": {"납": 8.0, "카드뮴": 0.7, "비소": 0.07}},
    ],
}
AREA_UNIT = "µg/cm2"
VOL_UNIT = "mg/L"


def _glass(limits, results=None, unit=AREA_UNIT, material="무착색유리제(가열조리용)"):
    return SampleTest(
        material=material, unit=unit, limits=limits, results=results or {}, record_no="R1"
    )


def test_tag_with_results():
    unit, lim, res = parse_tag("바스켓 [단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]")
    assert (
        unit == AREA_UNIT
        and lim == {"납": 8.0, "카드뮴": 0.7}
        and res == {"납": "0", "카드뮴": "불검출"}
    )


def test_1_skip_other_material():
    assert judge_report([SampleTest(material="고무제")], TABLE) == []


def test_2_missing_numbers():
    r = judge_sample(_glass({"납": 8.0}), TABLE)
    assert r.outcome == HUMAN and r.step == "2" and "카드뮴" in r.memo
    no_table = judge_sample(_glass({"납": 8.0, "카드뮴": 0.7}), {})
    assert no_table.outcome == HUMAN and no_table.step == "2"
    ceramic = judge_sample(
        SampleTest(material="도자기제", unit=AREA_UNIT, limits={"납": 8.0, "카드뮴": 0.7}), TABLE
    )
    assert ceramic.outcome == HUMAN and "비소" in ceramic.memo


def test_3_no_matching_row():
    r = judge_sample(_glass({"납": 9.0, "카드뮴": 0.7}, {"납": "0", "카드뮴": "0"}), TABLE)
    assert r.outcome == HUMAN and r.step == "3"


def test_3_text_ignored_numbers_decide_depth():
    """재질 이름에 '가열조리용'이 있어도 깊이는 숫자(면적당 8·0.7)로 — 2.5cm 미만(에어프라이어 유리 예)."""
    r = judge_sample(_glass({"납": 8.0, "카드뮴": 0.7}, {"납": "0", "카드뮴": "불검출"}), TABLE)
    assert r.outcome == OK and r.depth == "깊이 2.5cm 미만"
    assert r.value == "깊이 2.5cm 미만, 가열조리용"


def test_3_1_detail_missing_keeps_depth():
    table = {
        "유리제": [
            {
                "depth_min_cm": 2.5,
                "volume_max_ml": 600,
                "unit": VOL,
                "limits": {"납": 1.5, "카드뮴": 0.5},
            },
            {
                "depth_min_cm": 2.5,
                "volume_min_ml": 600,
                "unit": VOL,
                "limits": {"납": 1.5, "카드뮴": 0.5},
            },
        ]
    }
    r = judge_sample(
        _glass({"납": 1.5, "카드뮴": 0.5}, {"납": "0", "카드뮴": "0"}, VOL_UNIT, "무착색유리제"),
        table,
    )
    assert r.outcome == DETAIL and r.value == "깊이 2.5cm 이상" and "용량" in r.memo


def test_3_1_volume_from_numbers():
    r = judge_sample(
        _glass({"납": 0.75, "카드뮴": 0.25}, {"납": "0", "카드뮴": "0"}, VOL_UNIT, "무착색유리제"),
        TABLE,
    )
    assert r.outcome == OK and r.value == "깊이 2.5cm 이상, 용량 600mL 이상"


def test_3_2_over_limit_or_empty():
    over = judge_sample(_glass({"납": 8.0, "카드뮴": 0.7}, {"납": "9", "카드뮴": "0"}), TABLE)
    assert over.outcome == SUSPECT and "기준 초과" in over.memo and over.value  # 깊이는 그대로
    empty = judge_sample(_glass({"납": 8.0, "카드뮴": 0.7}), TABLE)
    assert (
        empty.outcome != SUSPECT and "측정값 기록 없음" in empty.memo
    )  # 기록 없음 ≠ 부적합(12/09)


def test_3_3_history_differs_memo_only():
    r = judge_sample(
        _glass({"납": 8.0, "카드뮴": 0.7}, {"납": "0", "카드뮴": "0"}),
        TABLE,
        "액체를 채웠을 때 깊이 2.5 cm 이상",
    )
    assert r.outcome == OK and r.value.startswith("깊이 2.5cm 미만") and "이력과 다름" in r.memo


def test_0_each_material_separately():
    glass = _glass({"납": 8.0, "카드뮴": 0.7}, {"납": "0", "카드뮴": "0"})
    ceramic = SampleTest(
        material="도자기제", unit=AREA_UNIT, limits={"납": 8.0, "카드뮴": 0.7}
    )  # 비소 없음
    out = judge_report([glass, ceramic], TABLE)
    assert [r.outcome for r in out] == [OK, HUMAN]  # 한 재질이 사람 확인이어도 유리는 확정
    assert combine(out) == "깊이 2.5cm 미만, 가열조리용"


def test_item_only_in_one_row_does_not_stop():
    """가열조리용 줄에만 비소: 2단계에서 멈추지 않되, 그 줄로 맞으면 비소 없음 → 사람 확인(12/09)."""
    table = {
        "도자기제": [
            {
                "depth_min_cm": 2.5,
                "heat": True,
                "unit": VOL,
                "limits": {"납": 0.5, "카드뮴": 0.05, "비소": 0.05},
            },
            {
                "depth_min_cm": 2.5,
                "heat": False,
                "volume_max_ml": 1100,
                "unit": VOL,
                "limits": {"납": 2.0, "카드뮴": 0.5},
            },
            {
                "depth_min_cm": 2.5,
                "heat": False,
                "volume_min_ml": 3000,
                "unit": VOL,
                "limits": {"납": 0.5, "카드뮴": 0.25},
            },
            {"flat": True, "unit": AREA, "limits": {"납": 8.0, "카드뮴": 0.7}},
        ]
    }
    s = SampleTest(
        material="도자기제",
        unit="mg/L",
        limits={"납": 0.5, "카드뮴": 0.05},
        results={"납": "0.0", "카드뮴": "0.00"},
        record_no="R1",
    )
    r = judge_sample(s, table)
    # 2단계에서 멈추지 않고 줄은 찾지만, 맞춘 줄이 요구하는 비소가 없으니 확정하지 않는다(12/09 LSY)
    assert r.outcome == HUMAN and r.step == "3-1" and "2.5cm 이상" in r.value
    assert r.missing == ["비소"]
    assert "비소" in r.memo
