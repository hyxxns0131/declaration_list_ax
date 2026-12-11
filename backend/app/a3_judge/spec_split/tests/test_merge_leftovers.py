"""스위치가 꺼지면 예전 세트 짝 행을 합친다(SAMC 답 12/10). 고친 값 있는 세트는 그대로."""

from types import SimpleNamespace

from app.a3_judge.spec_split import actions
from app.core.schema.fields import Field
from app.core.schema.history import HistoryRow


def _rows():
    p1 = HistoryRow(row_id="p1", shipper_id="B")
    k1 = HistoryRow(row_id="p1-s2", shipper_id="B", parent_row_id="p1")
    p2 = HistoryRow(row_id="p2", shipper_id="B")
    k2 = HistoryRow(row_id="p2-s2", shipper_id="B", parent_row_id="p2")
    k2.cells["영문 제품명"] = Field(final_value="X")
    return [p1, k1, p2, k2]


def test_merge_only_untouched(monkeypatch):
    import app.a4_settings.engine.service as eng

    merged = []
    monkeypatch.setattr(eng, "get_rules", lambda sid: SimpleNamespace(split_row_by_spec_class=False))
    monkeypatch.setattr(actions.work_db, "list_rows", lambda sid: _rows())
    monkeypatch.setattr(actions, "merge", lambda pid: merged.append(pid))
    assert actions.merge_leftovers("B") == 1
    assert merged == ["p1"]


def test_switch_on_keeps(monkeypatch):
    import app.a4_settings.engine.service as eng

    monkeypatch.setattr(eng, "get_rules", lambda sid: SimpleNamespace(split_row_by_spec_class=True))
    assert actions.merge_leftovers("B") == 0
