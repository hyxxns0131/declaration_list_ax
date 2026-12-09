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
    return row.cells[j.COLOR_COLUMN]


def test_multi_color_split_and_name_match(monkeypatch):
    c = _run(monkeypatch, "STONEWARE (MERINGUE BOWL)")
    assert c.ai_value == "MERINGUE"
    cands = [e.note for e in c.evidence if e.note.startswith(j.COLOR_CAND)]
    assert len([x for x in cands if x.startswith("색 후보: MERINGUE ")]) == 1  # 두 번 안 나옴
    assert all("/" not in x.split(" (")[0] for x in cands)


def test_no_match_keeps_reason(monkeypatch):
    c = _run(monkeypatch, "STONEWARE (BOWL)")
    assert c.ai_value is None and "못 고름" in c.evidence[0].note
