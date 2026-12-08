"""12/08: 재질 구분은 법령(공전 표) + 성적서 숫자 우선. 이력·기업 설정 고정은 메모만."""

from app.a3_judge.pipeline import judge_row
from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import _spec, _spec_from_override, _spec_from_same_record
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_MATERIAL, C_RECORD, C_SPEC, HistoryRow
from app.core.schema.record import Record, SamplePart

TABLE = {
    "_source": "공전 구분 표(시험)",
    "유리제": [
        {
            "depth_max_cm": 2.5,
            "unit": "area",
            "limits": {"납": 8.0, "카드뮴": 0.7},
            "label": "얕은",
        },
        {
            "depth_min_cm": 2.5,
            "heat": True,
            "unit": "volume",
            "limits": {"납": 0.5, "카드뮴": 0.05},
        },
    ],
}


def _setup(monkeypatch, rules=None):
    from app.a3_judge.spec_class import law_table

    monkeypatch.setattr(law_table, "law_spec_table", lambda: TABLE)
    rec = Record(
        record_no="202300000001",
        materials=["무착색유리제(가열조리용)"],
        sample_parts=[
            SamplePart(
                material="무착색유리제(가열조리용)",
                part="바스켓 [단위 µg/cm2 | 납 8 → 0 | 카드뮴 0.7 → 불검출]",
            )
        ],
    )
    old = HistoryRow(row_id="h", shipper_id="T", model="AF-0")
    old.set_ai(C_RECORD, "202300000001 (2023.12.12)")
    old.set_ai(C_SPEC, "액체를 채웠을 때 깊이 2.5 cm 이상")
    row = HistoryRow(row_id="r", shipper_id="T", model="AF-1")
    row.set_ai(C_MATERIAL, "고무제, 무착색유리제(가열조리용)")
    row.set_ai(C_RECORD, "202300000001 (2023.12.12)")
    row.set_ai(C_SPEC, "액체를 채웠을 때 깊이 2.5 cm 이상")  # 이력에서 온 값
    ctx = JudgeContext(
        settings=merge_rules({}, rules or {}, "T"), history=[old], records=[rec], products={}
    )
    return row, ctx


def test_law_beats_history_with_memo(monkeypatch):
    row, ctx = _setup(monkeypatch)
    _spec(row, ctx)
    _spec_from_same_record(row, ctx)
    cell = row.cells[C_SPEC]
    assert cell.value == "깊이 2.5cm 미만, 가열조리용" and cell.flag == "ok"
    assert "이력과 다름" in cell.memo
    assert any(e.ref == judge_row.LAW_REF for e in cell.evidence)


def test_override_is_memo_only(monkeypatch):
    rules = {"record_spec_overrides": [{"record_no": "202300000001", "spec": "깊이 2.5cm 이상"}]}
    row, ctx = _setup(monkeypatch, rules)
    _spec(row, ctx)
    _spec_from_override(row, ctx)
    assert row.text(C_SPEC) == "깊이 2.5cm 미만, 가열조리용"
    assert "기업 설정 실적별 재질 구분 고정" in row.cells[C_SPEC].memo


def test_final_value_kept(monkeypatch):
    row, ctx = _setup(monkeypatch)
    row.cells[C_SPEC].final_value = "담당자 값"
    _spec(row, ctx)
    assert row.text(C_SPEC) == "담당자 값"
