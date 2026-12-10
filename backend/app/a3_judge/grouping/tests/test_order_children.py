from app.a3_judge.grouping.order import sort_rows
from app.core.schema.history import C_NAME_EN, HistoryRow


def _r(rid: str, name: str, parent: str | None = None) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="B", parent_row_id=parent)
    r.set_ai(C_NAME_EN, name, [])
    return r


def test_set_child_stays_under_parent():
    rows = [
        _r("a", "X BABY - BOWL"),
        _r("a-s2", "X BABY - SPOON", "a"),
        _r("b", "X BABY - BOWL"),
        _r("b-s2", "X BABY - SPOON", "b"),
    ]
    assert [r.row_id for r in sort_rows(rows, ["name_en"])] == ["a", "a-s2", "b", "b-s2"]
