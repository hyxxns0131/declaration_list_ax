"""HS 결정 12/04 (가): 이전 규칙 기간 행은 빈 칸만 채우고, 나중에 채운 칸은 시트에서 노란색으로 남긴다.
기록에는 확인함·승인 행만 넣고 나머지는 개수만. 가상 행·임시 DB만 쓴다."""

import pytest

from app.a1_history.arrival.service import fill_empty
from app.a1_history.rows import service as rows_service
from app.a3_judge.history_sheet.service import HIGHLIGHT_COLOR, highlight_cells, paint_requests
from app.a3_judge.snapshot.service import build_snapshot
from app.a4_settings.engine import service as engine
from app.core.config import get_settings
from app.core.schema.declaration import Declaration, DeclarationKey
from app.core.schema.history import C_APPROVAL, C_ARRIVAL, C_BL, C_VESSEL, COLUMNS, HistoryRow
from app.core.storage import local_db, work_db
from app.core.unipass.client import CargoInfo

NOW = "2026-12-04T10:00:00+09:00"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    local_db.migrate()
    yield
    get_settings.cache_clear()


def _row(rid: str, since: str | None) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A", model=rid, rule_since=since)
    r.set_ai(C_BL, "BLLATE01")
    r.set_ai(C_VESSEL, "기존 모선")
    return r


def _cargo() -> CargoInfo:
    return CargoInfo(
        bl_no="BLLATE01",
        vessel="유니패스 모선",
        arrival_date="2026-12-05",
        arrival_place_code="03077001",
        source="live",
    )


def test_fill_empty_keeps_existing_values():
    r = _row("o1", None)
    got = fill_empty(r, _cargo())
    assert C_ARRIVAL in got and r.text(C_ARRIVAL) == "2026-12-05"
    assert r.text(C_VESSEL) == "기존 모선"  # 이미 있는 값은 그대로
    assert C_VESSEL not in r.filled_after_period and C_ARRIVAL in r.filled_after_period
    assert fill_empty(r, _cargo()) == []  # 두 번째는 채울 빈 칸이 없음
    assert fill_empty(r, None) == []


def test_refresh_old_rows_only_fill_empty(monkeypatch):
    monkeypatch.setattr(engine, "current_rules_since", lambda _sid: NOW)
    monkeypatch.setattr(rows_service, "get_cargo", lambda bl, use_cache=True: _cargo())
    monkeypatch.setattr(rows_service, "rejudge", lambda sid: 0)

    def must_not_finish(*_a, **_k):
        raise AssertionError("이전 기간 행은 대조·재계산하지 않음")

    monkeypatch.setattr(rows_service, "_finish", must_not_finish)
    work_db.save_rows([_row("o1", None)])
    out = rows_service.refresh("A")
    assert out["late_filled"] == 1 and out["rows"] == 0
    got = work_db.get_row("o1")
    assert got.text(C_ARRIVAL) == "2026-12-05" and got.text(C_VESSEL) == "기존 모선"
    assert C_ARRIVAL in got.filled_after_period


def test_highlight_old_rows_empty_and_late_filled():
    old, new = _row("o1", None), _row("n1", NOW)
    old.filled_after_period.append(C_ARRIVAL)
    old.set_ai(C_ARRIVAL, "2026-12-05")  # 나중에 채워짐 → 그래도 노란색
    cells = highlight_cells("A", [old, new], [["o1"], ["n1"]], {"o1"})
    cols = list(COLUMNS)
    rows_hit = {r for r, _c in cells}
    assert rows_hit == {2}  # 지금 기간 행(4행)은 칠하지 않음
    hit_cols = {cols[c] for _r, c in cells}
    assert C_ARRIVAL in hit_cols and C_BL not in hit_cols and C_VESSEL not in hit_cols
    assert C_APPROVAL not in hit_cols  # 필수·유니패스 칸만
    reqs = paint_requests(0, [["안내"], cols, ["x"] * len(cols)], 19, cells)
    yellow = [q for q in reqs if q["repeatCell"]["cell"]["userEnteredFormat"]]
    assert yellow and HIGHLIGHT_COLOR == "#ffff00"


def test_snapshot_only_final_counts_others():
    a, b = _row("a", None), _row("b", None)
    a.confirmed = True
    d = Declaration(declaration_id="D1", shipper_id="A", key=DeclarationKey(), row_ids=["a", "b"])
    snap = build_snapshot("A", [a, b], [d], "t", only_final=True)
    assert snap["counts"]["rows"] == 1 and snap["counts"]["unconfirmed"] == 1
    assert len(snap["item_sheet"]["declarations"][0]["rows"]) == 1
    full = build_snapshot("A", [a, b], [d], "t")
    assert full["counts"]["rows"] == 2 and "unconfirmed" not in full["counts"]
