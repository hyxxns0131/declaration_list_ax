"""세트 상품 재질 구분별 행 나누기(KHS 요청 12/09): 스위치 켬/끔, 확정 값·승인 행, 다시 판단."""

import pytest

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_batch import judge_rows
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import (
    C_APPROVAL,
    C_CARTONS,
    C_MATERIAL,
    C_NAME_EN,
    C_NAME_KO,
    C_NET,
    C_PRICE,
    C_QTY,
    C_RECORD,
    C_SPEC,
    HistoryRow,
)
from app.core.schema.record import Record, SamplePart


@pytest.fixture(autouse=True)
def _tmp_data(tmp_path, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(get_settings(), "data_dir", str(tmp_path))


def _ctx(on: bool, history: list[HistoryRow]) -> JudgeContext:
    over = {"split_row_by_spec_class": True} if on else {}
    ctx = JudgeContext(settings=merge_rules({}, over, "T"), history=history, products={})
    ctx.records = [
        Record(
            record_no="202400000001",
            materials=["도자기제"],
            sample_parts=[
                SamplePart(part="MERINGUE BOWL (2.5 이상)", material="도자기제"),
                SamplePart(part="MERINGUE PLATE (2.5 미만)", material="도자기제"),
                SamplePart(part="MERINGUE SPOON (2.5 미만)", material="도자기제"),
            ],
        )
    ]
    return ctx


def _row() -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="T", model="M1")
    r.set_ai(C_NAME_KO, "식탁용식기")
    r.set_ai(C_NAME_EN, "STONEWARE (MERINGUE BABY)")
    r.set_ai(C_MATERIAL, "도자기제")
    r.set_ai(C_RECORD, "202400000001 (2024.01.02)")
    r.cells[C_MATERIAL].final_value = "도자기제"  # 담당자가 정한 재질·실적(판단이 바꾸지 않게)
    r.cells[C_RECORD].final_value = "202400000001 (2024.01.02)"
    r.set_ai(C_QTY, 10)
    r.set_ai(C_CARTONS, 10)
    r.set_ai(C_PRICE, 500)
    r.set_ai(C_NET, 50)
    return r


def _run(on: bool, rows: list[HistoryRow] | None = None) -> list[HistoryRow]:
    rows = rows or [_row()]
    return judge_rows(rows, _ctx(on, rows))


def test_off_keeps_one_row():
    out = _run(False)
    assert len(out) == 1 and " / " in out[0].text(C_SPEC)


def test_on_splits_by_spec():
    out = _run(True)
    assert len(out) == 2
    a, b = out
    assert a.text(C_SPEC) == "깊이 2.5cm 이상" and b.text(C_SPEC) == "깊이 2.5cm 미만"
    assert a.text(C_NAME_EN).endswith(" - BOWL") and b.text(C_NAME_EN).endswith(" - PLATE·SPOON")
    assert b.parent_row_id == "r1" and b.row_id == "r1-s2"
    assert b.val(C_QTY) == 10 and b.val(C_CARTONS) == 10
    assert b.val(C_PRICE) == 0 and b.val(C_NET) == 0 and a.val(C_PRICE) == 500
    assert b.text(C_MATERIAL) == a.text(C_MATERIAL) and b.text(C_RECORD) == a.text(C_RECORD)


def test_rejudge_does_not_split_twice():
    first = _run(True)
    again = judge_rows(first, _ctx(True, first))
    assert [r.row_id for r in again] == ["r1", "r1-s2"]
    assert again[0].text(C_NAME_EN) == "STONEWARE (MERINGUE BABY) - BOWL"


def test_final_value_or_approved_not_split():
    r = _row()
    r.cells.setdefault(C_SPEC, r.cells[C_NAME_KO].model_copy()).final_value = "깊이 2.5cm 이상"
    assert len(_run(True, [r])) == 1
    r2 = _row()
    r2.set_ai(C_APPROVAL, "12345")
    assert len(_run(True, [r2])) == 1


def test_merge_choice_stops_split():
    from app.a3_judge.spec_split import store

    store.set_off("T", "r1")
    assert len(_run(True)) == 1


def test_merge_restores_name():
    """합치기 뒤 다시 판단: 원래 행의 ' - BOWL'을 떼고 세트 하나로."""
    from app.a3_judge.spec_split import store

    first = _run(True)
    store.set_off("T", "r1")
    again = judge_rows(first[:1], _ctx(True, first[:1]))
    assert len(again) == 1 and again[0].text(C_NAME_EN) == "STONEWARE (MERINGUE BABY)"
    assert " / " in again[0].text(C_SPEC)
