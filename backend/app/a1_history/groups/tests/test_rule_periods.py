"""규칙 기간(AGENTS 5-6, JUJ 요청 ②③ 12/04): 이전 기간 행은 다시 판단·다시 만들지 않고, 기간이 다른 행은 한 신고건에 넣지 않는다.
가상 행·임시 DB만 쓴다. 지금 규칙 기간은 engine.current_rules_since를 바꿔 끼워 정한다."""

import pytest

from app.a1_history.groups import service as groups
from app.a1_history.rows import service as rows_service
from app.a4_settings.engine import service as engine
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.history import C_BL, C_CARGO, C_MAKER, C_MATERIAL, C_NAME_KO, HistoryRow
from app.core.storage import local_db, work_db, work_db_more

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


def _period(monkeypatch, since: str | None) -> None:
    monkeypatch.setattr(engine, "current_rules_since", lambda _sid: since)


def _row(rid: str, model: str, since: str | None) -> HistoryRow:
    r = HistoryRow(row_id=rid, shipper_id="A", model=model, rule_since=since)
    r.set_ai(C_BL, "BLPERIOD01")
    r.set_ai(C_CARGO, "26TESTCARGO0000001")
    r.set_ai(C_MAKER, "가상제조 (TESTFAC01)")
    r.set_ai(C_MATERIAL, "금속제")
    r.set_ai(C_NAME_KO, "가상 냄비")
    return r


def test_rejudge_skips_old_period_rows(monkeypatch):
    _period(monkeypatch, NOW)
    work_db.save_rows([_row("old1", "M-1", None), _row("new1", "M-2", NOW)])
    seen: list[str] = []

    def fake_judge(shipper_id, targets, history, **kw):
        seen.extend(r.row_id for r in targets)
        assert {h.row_id for h in history} == {"old1", "new1"}  # 근거(이력)로는 둘 다 읽는다
        return targets

    monkeypatch.setattr(rows_service, "judge_rows", fake_judge)
    assert rows_service.rejudge("A") == 1
    assert seen == ["new1"]
    seen.clear()
    assert (
        rows_service.rejudge("A", ["old1"]) == 0
    )  # 칸 수정 뒤 그 행만 다시 판단 → 이전 기간이면 안 함
    assert seen == []


def test_rebuild_keeps_old_period_shipment(monkeypatch):
    _period(monkeypatch, NOW)
    old = [_row("old1", "M-1", None)]
    work_db.save_rows(old)

    def must_not_build(*_a, **_k):
        raise AssertionError("이전 기간 선적 건을 새 규칙으로 다시 만들면 안 됨")

    monkeypatch.setattr(rows_service, "build_rows", must_not_build)
    assert rows_service.old_period_rows("A", old)
    assert rows_service.rebuild_bl("A", "BLPERIOD01", [], old) == ([], ["old1"])
    before = work_db.get_row("old1").model_dump(mode="json")
    assert rows_service.rebuild_all("A")["held"] == 1
    assert work_db.get_row("old1").model_dump(mode="json") == before


def test_no_period_recorded_yet_means_one_period(monkeypatch):
    _period(monkeypatch, None)  # 규칙을 바꾼 적 없음 → 모든 행이 지금 기간
    rows = [_row("a", "M-1", None)]
    assert rows_service.old_period_rows("A", rows) == []


def test_move_rejects_mixed_periods(monkeypatch):
    _period(monkeypatch, None)
    work_db.save_rows([_row("old1", "M-1", None)])
    groups.recompute("A")  # 규칙을 바꾸기 전에 묶인 신고건
    _period(monkeypatch, NOW)
    work_db.save_rows([_row("new1", "M-2", NOW)])
    groups.recompute("A")
    d = {r.row_id: r.declaration_id for r in work_db.list_rows("A")}
    assert d["old1"] and d["new1"] and d["old1"] != d["new1"]

    with pytest.raises(AppError) as e:
        groups.move("A", ["new1"], d["old1"])  # 이전 기간 신고건에 지금 기간 행
    assert e.value.status == 409
    with pytest.raises(AppError):
        groups.move("A", ["old1", "new1"], "new")  # 두 기간을 새 신고건 하나로
    with pytest.raises(AppError):
        groups.merge("A", d["new1"], d["old1"])
    after = {r.row_id: r.declaration_id for r in work_db.list_rows("A")}
    assert after == d  # 거부되면 아무것도 바뀌지 않음

    out = groups.move("A", ["new1"], "new")  # 같은 기간끼리는 그대로 된다
    assert work_db.get_row("new1").group_override == out["declaration_id"]


def test_old_period_manual_declaration_kept_as_saved(monkeypatch):
    _period(monkeypatch, None)
    work_db.save_rows([_row("r1", "M-1", None), _row("r2", "M-2", None)])
    groups.recompute("A")
    did = groups.move("A", ["r1"], "new")["declaration_id"]  # 담당자가 나눈 신고건
    saved = next(x for x in work_db_more.list_declarations("A") if x.declaration_id == did)

    _period(monkeypatch, NOW)  # 규칙이 바뀌어 r1·r2는 이전 기간이 됨

    def must_not_regroup(*_a, **_k):
        raise AssertionError("이전 기간의 사람이 정한 신고건을 새 규칙으로 다시 계산하면 안 됨")

    monkeypatch.setattr(groups, "declarations_for", must_not_regroup)
    groups.apply_overrides("A")
    again = next(x for x in work_db_more.list_declarations("A") if x.declaration_id == did)
    assert again == saved
