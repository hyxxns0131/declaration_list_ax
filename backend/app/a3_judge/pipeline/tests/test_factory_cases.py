"""제조사 미확정(후보 2곳)일 때 공장별 실적 결론, 📎 자료 확인 detail. 가상 값 (LSY 12/04)."""

from datetime import date

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import _factory_cases, judge_row_detail
from app.a4_settings.engine.service import merge_rules
from app.core.schema.fields import Field
from app.core.schema.history import C_MAKER, C_MATERIAL, C_NAME_KO, HistoryRow
from app.core.schema.record import Record


def _ctx(records):
    return JudgeContext(
        settings=merge_rules({"required_docs": ["CI"]}, {}, "T"),
        history=[],
        records=records,
        today=date(2026, 11, 11),
    )


def _row(flag="need_check", final=None):
    row = HistoryRow(row_id="r1", shipper_id="T", model="AF-1")
    row.cells[C_MAKER] = Field(ai_value="TEST CO (CN000000001)", final_value=final, flag=flag)
    row.cells[C_MATERIAL] = Field(ai_value="고무제, 폴리프로필렌")
    row.cells[C_NAME_KO] = Field(ai_value="에어프라이어(AF-1)")
    return row


REC = Record(
    record_no="202300000001",
    factory_code="CN000000001",
    materials=["고무제", "폴리프로필렌"],
    approved_on="2023-12-12",
)
MAKER = {
    "candidates": [{"code": "CN000000001", "address": "A"}, {"code": "CN000000002", "address": "B"}]
}


def test_two_factories_split_conclusion():
    lines = _factory_cases(_row(), _ctx([REC]), MAKER)
    assert lines[0].startswith("공장이 CN000000001면 실적 202300000001")
    assert lines[1] == "공장이 CN000000002면 유효 실적 없음 → 정밀검사 대상"


def test_no_split_when_maker_decided():
    assert _factory_cases(_row(final="TEST CO (CN000000001)"), _ctx([REC]), MAKER) == []
    assert _factory_cases(_row(flag="ok"), _ctx([REC]), MAKER) == []
    assert _factory_cases(_row(), _ctx([REC]), {"candidates": MAKER["candidates"][:1]}) == []


def test_detail_has_new_keys():
    d = judge_row_detail(HistoryRow(row_id="n1", shipper_id="T", model="M1"), _ctx([]))[1]
    assert d["source_review"] == [] and d["factory_cases"] == []
