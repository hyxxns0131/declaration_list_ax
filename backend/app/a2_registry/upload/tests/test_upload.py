def test_part_with_remark_spec():
    """12/05: 비고에만 있는 깊이('…BOWL(2.5 이상)')를 부위에 붙여 실적에 남긴다."""
    from app.a2_registry.upload.service import part_with_remark_spec

    assert part_with_remark_spec("BOWL", "검체(1) BRIGE BOWL(2.5 이상)") == "BOWL (2.5 이상)"
    assert part_with_remark_spec("접시", "검체(10) COOL MINT 접시 (2.5 미만)") == "접시 (2.5 미만)"
    assert part_with_remark_spec("볼 *2.5cm이상", "아무 글") == "볼 *2.5cm이상"
    assert part_with_remark_spec("BOWL", "검체(1)") == "BOWL"


def test_test_units_to_part():
    from app.a2_registry.upload.models import TestReport
    from app.a2_registry.upload.service import attach_test_units, part_with_remark_spec

    r = TestReport.model_validate(
        {
            "samples": [
                {
                    "material": "무착색유리제(가열조리용)",
                    "part": "바스켓 전면",
                    "remark": "검체(1)/바스켓 전면",
                }
            ],
            "tests": [
                {"item": "납", "unit": "µg/cm2", "limit": "8 이하", "remark": "검체(1)"},
                {"item": "카드뮴", "unit": "µg/cm2", "limit": "0.7 이하", "remark": "검체(1)"},
            ],
        }
    )
    attach_test_units(r.samples, r.tests)
    s = r.samples[0]
    assert (
        part_with_remark_spec(s.part, s.remark, s.unit)
        == "바스켓 전면 [단위 µg/cm2 | 납 8 | 카드뮴 0.7]"
    )
