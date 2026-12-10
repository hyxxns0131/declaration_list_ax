"""세트 행: 재질 구분마다 실적을 실적접수번호 칸 안에서 줄을 나눠 맞춘다(12/10 SAMC 답)."""

from datetime import date

from app.a3_judge.item_sheet.record_map import row_record_nos
from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import SET_RECORD_NOTE, _record
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_MAKER, C_MATERIAL, C_RECORD, C_SPEC, HistoryRow
from app.core.schema.record import Record


def _row(spec: str) -> HistoryRow:
    row = HistoryRow(row_id="r1", shipper_id="T", model="SET-1")
    row.set_ai(C_MAKER, "가상공장 (F0001)", [])
    row.set_ai(C_MATERIAL, "도자기제", [])
    row.set_ai(C_SPEC, spec, [])
    return row


def _ctx() -> JudgeContext:
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.today = date(2026, 12, 10)
    ctx.records = [
        Record(
            record_no="202400000011",
            factory_code="F0001",
            materials=["도자기제"],
            spec_class="깊이 2.5cm 이상",
            approved_on="2024-05-01",
        ),
        Record(
            record_no="202400000022",
            factory_code="F0001",
            materials=["도자기제"],
            spec_class="깊이 2.5cm 미만",
            approved_on="2024-06-01",
        ),
    ]
    return ctx


def test_set_row_gets_one_record_per_spec():
    row = _row("깊이 2.5cm 이상 / 깊이 2.5cm 미만")
    _record(row, None, _ctx(), "")
    cell = row.cells[C_RECORD]
    assert cell.ai_value == (
        "깊이 2.5cm 이상: 202400000011 (2024.05.01)\n깊이 2.5cm 미만: 202400000022 (2024.06.01)"
    )
    assert cell.memo == SET_RECORD_NOTE
    assert row_record_nos(row) == ["202400000011", "202400000022"]


def test_single_spec_row_unchanged():
    row = _row("깊이 2.5cm 미만")
    _record(row, None, _ctx(), "")
    assert row.cells[C_RECORD].ai_value == "202400000022 (2024.06.01)"
