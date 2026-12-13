"""재질 구분을 시험성적서 검체 글자에서(12/04: '볼 *2.5cm이상: 도자기제')."""

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import _spec_from_reports, spec_conditions
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_NAME_KO, C_RECORD, HistoryRow
from app.core.schema.record import Record, SamplePart


def test_conditions():
    assert spec_conditions("볼 *2.5cm이상: 도자기제") == ["깊이 2.5cm 이상"]
    assert spec_conditions("냄비 3L 이상") == ["용량 3L 이상"]
    assert spec_conditions("뚜껑: 폴리프로필렌") == []


def _ctx(parts: list[SamplePart]) -> JudgeContext:
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.records = [Record(record_no="202400000001", sample_parts=parts)]
    return ctx


def _row(name_ko: str) -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="T", model="M1")
    r.set_ai(C_NAME_KO, name_ko)
    r.set_ai(C_RECORD, "202400000001 (2024.01.02)")
    return r


def test_one_condition_used():
    got = _spec_from_reports(
        _row("도자기 그릇"), _ctx([SamplePart(part="볼 *2.5cm이상", material="도자기제")])
    )
    assert got and got[0] == "깊이 2.5cm 이상"


def test_many_conditions_pick_by_part_name():
    parts = [
        SamplePart(part="볼 *2.5cm이상", material="도자기제"),
        SamplePart(part="접시 *2.5cm미만", material="도자기제"),
    ]
    assert _spec_from_reports(_row("도자기 접시"), _ctx(parts))[0] == "깊이 2.5cm 미만"
    assert _spec_from_reports(_row("도자기 세트"), _ctx(parts)) is None


def test_spec_report_before_same_model_history():
    """재질 구분만은 성적서가 같은 모델 이력보다 먼저(HS 요청 12/08). 성적서로 못 정하면 이력."""
    from app.a3_judge.pipeline.judge_row import _spec_report_first
    from app.core.schema.history import C_MATERIAL, C_SPEC

    def row() -> HistoryRow:
        r = _row("도자기 그릇")
        r.set_ai(C_MATERIAL, "도자기제")
        r.set_ai(C_SPEC, "깊이 2.5cm 미만, 용량 1.1L 미만")  # 지난 판단에서 이력으로 넣은 값
        return r

    past = HistoryRow(row_id="p1", shipper_id="T", model="M1")
    past.set_ai(C_MATERIAL, "도자기제")
    past.set_ai(C_SPEC, "깊이 2.5cm 미만, 용량 1.1L 미만")

    r = row()
    _spec_report_first(r, _ctx([SamplePart(part="볼 *2.5cm이상", material="도자기제")]), past)
    assert r.text(C_SPEC) == "깊이 2.5cm 이상"
    assert any(e.source == "TEST_REPORT" for e in r.cells[C_SPEC].evidence)

    r = row()
    _spec_report_first(r, _ctx([]), past)  # 성적서에 구분 없음 → 이력
    assert r.text(C_SPEC) == "깊이 2.5cm 미만, 용량 1.1L 미만"
    assert any(e.source == "HISTORY" for e in r.cells[C_SPEC].evidence)

    r = row()
    r.cells[C_SPEC].final_value = "용량 3L 이상"  # 담당자 값은 그대로
    _spec_report_first(r, _ctx([SamplePart(part="볼 *2.5cm이상", material="도자기제")]), past)
    assert r.text(C_SPEC) == "용량 3L 이상"


def test_english_part_names_with_remark_depth():
    """12/08 B사 성적서: 부위 'MERINGUE BOWL (2.5 이상)'·'NECTAR SPOON (2.5 미만)'·'COOL MINT 접시 (2.5 미만)'."""
    parts = [
        SamplePart(part="MERINGUE BOWL (2.5 이상)", material="도자기제"),
        SamplePart(part="CREAM BOWL (2.5 이상)", material="도자기제"),
        SamplePart(part="NECTAR SPOON (2.5 미만)", material="도자기제"),
        SamplePart(part="COOL MINT 접시 (2.5 미만)", material="도자기제"),
    ]
    # 부위 이름 그대로 있음
    assert (
        _spec_from_reports(_row("STONEWARE (MERINGUE BOWL)"), _ctx(parts))[0] == "깊이 2.5cm 이상"
    )
    # 이름은 없지만 종류 낱말(BOWL)이 같고 BOWL 검체가 모두 같은 구분
    assert _spec_from_reports(_row("STONEWARE (SHALLOT BOWL)"), _ctx(parts))[0] == "깊이 2.5cm 이상"
    assert (
        _spec_from_reports(_row("STONEWARE (SHALLOT PLATE)"), _ctx(parts))[0] == "깊이 2.5cm 미만"
    )
    # 종류를 모르면 짐작하지 않음
    assert _spec_from_reports(_row("STONEWARE (SHALLOT SET)"), _ctx(parts)) is None


def test_part_name_with_digits_kept():
    """12/08: 부위 이름 속 숫자('3인용 BOWL')는 지우지 않는다."""
    from app.a3_judge.pipeline.judge_row import _part_label

    assert _part_label("3인용 BOWL (2.5 이상)") == "3인용 BOWL"
    assert _part_label("볼 *2.5cm이상: 도자기제") == "볼"
    assert _part_label("COOL MINT 접시 [단위 µg/cm2 | 납 8]") == "COOL MINT 접시"
    parts = [
        SamplePart(part="3인용 BOWL (2.5 이상)", material="도자기제"),
        SamplePart(part="2인용 BOWL (2.5 미만)", material="도자기제"),
    ]
    assert _spec_from_reports(_row("STONEWARE (3인용 BOWL)"), _ctx(parts))[0] == "깊이 2.5cm 이상"


def test_depth_from_row_name_when_no_report():
    """12/08: 성적서·이력에 없으면 제품명 글자의 깊이('…BOWL) 2.5미만')를 노란 확인 칸으로."""
    from app.a3_judge.pipeline.judge_row import _spec
    from app.core.schema.history import C_MATERIAL, C_NAME_EN, C_SPEC

    r = HistoryRow(row_id="r2", shipper_id="T", model="M2")
    r.set_ai(C_MATERIAL, "도자기제")
    r.set_ai(C_NAME_EN, "STONEWARE (PALM BOWL) 2.5미만")
    _spec(r, _ctx([]))
    c = r.cells[C_SPEC]
    assert c.ai_value == "깊이 2.5cm 미만" and c.flag == "need_check"
    assert c.evidence[0].source == "RULE"


def test_part_word_and_all_candidates_in_evidence():
    """12/08: 검체 이름 낱말(CREAM)로 맞춤. 못 정하면 성적서 후보를 비고·근거에 모두 남김."""
    from app.a3_judge.pipeline.judge_row import _spec
    from app.core.schema.history import C_MATERIAL, C_NAME_EN, C_SPEC

    parts = [
        SamplePart(part="CREAM BOWL (2.5 이상)", material="도자기제"),
        SamplePart(part="MERINGUE BOWL (2.5 이상)", material="도자기제"),
        SamplePart(part="MERINGUE SPOON (2.5 미만)", material="도자기제"),
        SamplePart(part="NECTAR SPOON (2.5 미만)", material="도자기제"),
        SamplePart(part="COOL MINT 접시 (2.5 미만)", material="도자기제"),
    ]
    assert _spec_from_reports(_row("STONEWARE (CREAM)"), _ctx(parts))[0] == "깊이 2.5cm 이상"
    r = _row("식탁용식기")
    r.set_ai(C_MATERIAL, "도자기제")
    r.set_ai(C_NAME_EN, "STONEWARE (CAMOMILLE)")
    _spec(r, _ctx(parts))
    c = r.cells[C_SPEC]
    assert c.ai_value is None and "후보 5개는 근거에" in c.memo
    assert any("COOL MINT 접시 깊이 2.5cm 미만" in e.note for e in c.evidence)
    assert len([e for e in c.evidence if e.source == "TEST_REPORT"]) == 5


def test_names_in_product_give_all_their_specs():
    """12/08 LSY: 제품명 속 이름(MERINGUE)에 맞는 검체가 BOWL(이상)·SPOON(미만)이면 두 구분 모두."""
    parts = [
        SamplePart(part="MERINGUE BOWL (2.5 이상)", material="도자기제"),
        SamplePart(part="MERINGUE SPOON (2.5 미만)", material="도자기제"),
        SamplePart(part="CREAM BOWL (2.5 이상)", material="도자기제"),
    ]
    got = _spec_from_reports(_row("STONEWARE (MERINGUE/CAMOMILLE/NUTMEG BABY)"), _ctx(parts))
    assert got and got[0] == "깊이 2.5cm 이상 / 깊이 2.5cm 미만"
    assert "MERINGUE SPOON" in got[1] and "CREAM" not in got[1]
