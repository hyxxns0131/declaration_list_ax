"""12/01: 탭 4를 열 때 바뀐 게 없으면 다시 판단하지 않는다."""

from app.a3_judge.pipeline import freshness


def test_unchanged_until_inputs_change(tmp_path, monkeypatch):
    state = {"rows": ["a"]}
    monkeypatch.setattr(freshness, "_path", lambda: tmp_path / "judge_state.json")
    monkeypatch.setattr(freshness, "fingerprint", lambda sid: str(state["rows"]))
    assert not freshness.unchanged("A")  # 처음엔 판단
    freshness.remember("A")
    assert freshness.unchanged("A")  # 그대로면 건너뜀
    state["rows"].append("b")
    assert not freshness.unchanged("A")  # 바뀌면 다시


def test_judge_outputs_do_not_change_inputs():
    """12/08: 판단이 쓰는 칸의 프로그램 값이 바뀌어도 지문(입력)은 같고, 담당자 확정 값·서류 값이 바뀌면 다름."""
    from app.a3_judge.pipeline.freshness import _row_inputs
    from app.core.schema.history import C_MATERIAL, HistoryRow

    row = HistoryRow(row_id="r", shipper_id="T", model="M")
    row.set_ai("입수", 10)
    row.set_ai(C_MATERIAL, "고무제")
    before = _row_inputs(row)
    row.set_ai(C_MATERIAL, "고무제, 스테인레스", flag="need_check")
    row.set_note("라벨 재질", "x")
    assert _row_inputs(row) == before
    row.cells[C_MATERIAL].final_value = "고무제"
    assert _row_inputs(row) != before
    row.cells[C_MATERIAL].final_value = None
    row.set_ai("입수", 20)
    assert _row_inputs(row) != before
