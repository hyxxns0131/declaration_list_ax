from types import SimpleNamespace as N

import app.a3_judge.pipeline.judge_row as j
from app.core.schema.history import C_NAME_EN, HistoryRow


def _run(monkeypatch, name: str):
    monkeypatch.setattr(j, "_row_record_nos", lambda row, ctx: ["R"])
    parts = [
        N(part="BRIGE BOWL", color="MERINGUE/CAMOMILLE/NUTMEG, MERINGUE/CAMOMILLE, MERINGUE"),
        N(part="MERINGUE BOWL", color="MERINGUE"),
        N(part="CREAM BOWL", color="CREAM"),
    ]
    ctx = N(records=[N(record_no="R", sample_parts=parts)], rule=lambda k, d=None: True)
    row = HistoryRow(row_id="x", shipper_id="B")
    row.set_ai(C_NAME_EN, name, [])
    j._color_from_report(row, ctx)
    return row.cells.get(j.COLOR_COLUMN)


def test_set_name_picks_whole_combo(monkeypatch):
    assert (
        _run(monkeypatch, "STONEWARE (MERINGUE/CAMOMILLE/NUTMEG BABY)").ai_value
        == "MERINGUE/CAMOMILLE/NUTMEG"
    )
    assert _run(monkeypatch, "STONEWARE (MERINGUE/CAMOMILLE BOWL)").ai_value == "MERINGUE/CAMOMILLE"


def test_single_name_unchanged(monkeypatch):
    assert _run(monkeypatch, "STONEWARE (MERINGUE BOWL)").ai_value == "MERINGUE"
