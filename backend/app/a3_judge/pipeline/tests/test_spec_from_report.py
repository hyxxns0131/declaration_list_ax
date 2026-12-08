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
