"""묶음 되돌리기: 하기 전 묶음을 한 번에 다시 얹는다(12/11). 가상 행·임시 DB만."""

import pytest

from app.a1_history.groups import service as g
from app.core.config import get_settings
from app.core.schema.history import C_MAKER, C_MATERIAL, HistoryRow
from app.core.storage import local_db, work_db


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    local_db.migrate()
    yield
    get_settings.cache_clear()


def _rows() -> None:
    rows = []
    for i in range(4):
        r = HistoryRow(row_id=f"r{i}", shipper_id="A", model=f"M{i}")
        r.set_ai(C_MAKER, "가상공장 (F0001)")
        r.set_ai(C_MATERIAL, "스테인리스")
        rows.append(r)
    work_db.save_rows(rows)
    g.recompute("A")


def _overrides() -> dict:
    return {r.row_id: r.group_override for r in work_db.list_rows("A")}


def test_restore_puts_back_before_state():
    _rows()
    before = _overrides()
    g.move("A", ["r1", "r2"], "new")
    assert _overrides()["r1"]
    out = g.restore("A", before)
    assert out["rows"] == 2
    assert _overrides() == before


def test_restore_manual_group():
    _rows()
    g.move("A", ["r1"], "new")
    before = _overrides()
    g.undo("A", ["r1"])
    g.restore("A", before)
    assert _overrides() == before
    decl = {r.row_id: r.declaration_id for r in work_db.list_rows("A")}
    assert decl["r1"] == before["r1"]
