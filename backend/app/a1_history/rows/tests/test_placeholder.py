"""B/L만 먼저 들어와 만든 빈 '자료 추가 필요' 행은 CI·PL로 다시 만들 때 지운다(LSY 요청 12/08).
가상 행·임시 DB만 쓴다."""

import pytest

from app.a1_history.missing.service import MARK_CI_PL
from app.a1_history.rows import service as rows_service
from app.core.config import get_settings
from app.core.schema.history import C_APPROVAL, C_BL, C_NAME_KO, C_QTY, HistoryRow
from app.core.storage import local_db, work_db

BL = "BLTESTEMPTY01"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    local_db.migrate()
    yield
    get_settings.cache_clear()


def _empty(rid: str) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A")
    r.set_ai(C_BL, BL)
    r.set_ai(C_NAME_KO, MARK_CI_PL)
    return r


def _model(rid: str, model: str) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A", model=model)
    r.set_ai(C_BL, BL)
    r.set_ai(C_NAME_KO, f"가상 밥솥({model})")
    r.set_ai(C_QTY, 10)
    return r


def test_placeholder_conditions():
    assert rows_service._placeholder(_empty("e1"))
    assert not rows_service._placeholder(_model("m1", "TEST-01"))
    kept = _empty("e2")
    kept.cells[C_NAME_KO].final_value = "담당자 입력"
    assert not rows_service._placeholder(kept)  # 담당자 확정 값이 있으면 남긴다
    approved = _empty("e3")
    approved.set_ai(C_APPROVAL, "TEST-APPROVAL")
    assert not rows_service._placeholder(approved)  # 승인 행은 건드리지 않는다
    manual = _empty("e4")
    manual.manual = True
    assert not rows_service._placeholder(manual)


def _patch(monkeypatch, new_rows):
    monkeypatch.setattr(rows_service, "old_period_rows", lambda *_a: [])
    monkeypatch.setattr(rows_service, "get_cargo", lambda _bl: None)
    monkeypatch.setattr(rows_service, "build_rows", lambda *_a, **_k: new_rows)
    monkeypatch.setattr(rows_service, "judge_rows", lambda _sid, rows, *_a, **_k: rows)
    monkeypatch.setattr(rows_service, "apply_name_style", lambda *_a: None)
    monkeypatch.setattr(rows_service, "_finish", lambda *_a: None)
    monkeypatch.setattr(rows_service, "recompute", lambda _sid: None)


def test_rebuild_drops_empty_row_when_models_arrive(monkeypatch):
    old = _empty("old-empty")
    work_db.save_rows([old])
    _patch(monkeypatch, [_model("n1", "TEST-01"), _model("n2", "TEST-02")])
    rows_service.rebuild_bl("A", BL, [], [old])
    ids = {r.row_id for r in work_db.list_rows("A")}
    assert "old-empty" not in ids
    assert len(ids) == 2


def test_rebuild_keeps_empty_row_while_still_no_model(monkeypatch):
    old = _empty("old-empty")
    work_db.save_rows([old])
    _patch(monkeypatch, [_empty("again")])
    rows_service.rebuild_bl("A", BL, [], [old])
    assert "old-empty" in {r.row_id for r in work_db.list_rows("A")}
