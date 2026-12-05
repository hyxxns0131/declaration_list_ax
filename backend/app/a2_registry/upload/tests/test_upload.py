def test_part_with_remark_spec():
    """12/05: 비고에만 있는 깊이('…BOWL(2.5 이상)')를 부위에 붙여 실적에 남긴다."""
    from app.a2_registry.upload.service import part_with_remark_spec

    assert part_with_remark_spec("BOWL", "검체(1) BRIGE BOWL(2.5 이상)") == "BOWL (2.5 이상)"
    assert part_with_remark_spec("접시", "검체(10) COOL MINT 접시 (2.5 미만)") == "접시 (2.5 미만)"
    assert part_with_remark_spec("볼 *2.5cm이상", "아무 글") == "볼 *2.5cm이상"
    assert part_with_remark_spec("BOWL", "검체(1)") == "BOWL"
