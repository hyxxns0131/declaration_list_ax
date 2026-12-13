"""기업 설정 재질 구분 3개(JUJ 12/07) 판단 연결 — LSY 12/08."""

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import _spec_from_override, _spec_from_same_record
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_RECORD, C_SPEC, HistoryRow


def _ctx(rules: dict, history: list | None = None) -> JudgeContext:
    return JudgeContext(settings=merge_rules({}, rules, "T"), history=history or [], products={})


def test_override_beats_same_record_history():
    old = HistoryRow(row_id="h1", shipper_id="T", model="AF-1")
    old.set_ai(C_RECORD, "202300000001")
    old.set_ai(C_SPEC, "깊이 2.5cm 이상")
    row = HistoryRow(row_id="n1", shipper_id="T", model="AF-2")
    row.set_ai(C_RECORD, "202300000001 (2023.01.01)")
    ctx = _ctx(
        {"record_spec_overrides": [{"record_no": "202300000001", "spec": "깊이 2.5cm 미만"}]}, [old]
    )
    _spec_from_override(row, ctx)
    _spec_from_same_record(row, ctx)
    assert row.text(C_SPEC) == "깊이 2.5cm 미만"
    assert row.cells[C_SPEC].evidence[0].ref == "record_spec_overrides"


def test_override_keeps_final_and_model_filter():
    row = HistoryRow(row_id="n1", shipper_id="T", model="AF-2")
    row.set_ai(C_RECORD, "202300000001")
    rules = {
        "record_spec_overrides": [{"record_no": "202300000001", "model": "OTHER", "spec": "X"}]
    }
    _spec_from_override(row, _ctx(rules))
    assert row.text(C_SPEC) == ""
    row.set_ai(C_SPEC, "")
    row.cells[C_SPEC].final_value = "담당자 값"
    rules["record_spec_overrides"][0]["model"] = ""
    _spec_from_override(row, _ctx(rules))
    assert row.text(C_SPEC) == "담당자 값"
