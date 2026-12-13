"""이전 규칙 기간의 행은 새 규칙으로 다시 판단하지 않음(규칙 버전 기준 확정 12/03).

JUJ가 막은 경로(설정 저장 뒤 재계산)는 통과해야 하고,
KHS·LSY 파일에 있는 경로(신고건 다시 묶기·재판단 등)는 아직 과거 행에 새 규칙을 적용한다 →
xfail(strict=True)로 남겨 둔다. 그쪽이 고쳐지면 xfail이 '예상 밖 통과'로 실패하므로 표시를 지우면 된다.
실제 Supabase 접속 없음(토큰 없음 → core가 임시 DATA_DIR에 보관), 임시 rules·DATA_DIR·DB만.
"""

import json
import shutil
from types import SimpleNamespace

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR, current_rules_since, get_rules
from app.a4_settings.shippers import overrides
from app.a4_settings.shippers import service as shippers
from app.a4_settings.versions import held
from app.a4_settings.versions import service as versions
from app.core.config import get_settings
from app.core.schema.history import C_BL, C_CARGO, C_MAKER, C_MATERIAL, C_NAME_KO, HistoryRow
from app.core.storage import rule_versions, work_db, work_db_more


@pytest.fixture()
def rules(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("SUPABASE_URL", "https://example.supabase.co")
    monkeypatch.setenv("SUPABASE_ANON_KEY", "test-anon")
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    d = tmp_path / "rules"
    (d / "shippers").mkdir(parents=True)
    for name in ("catalog.json", "default.json", "customs_code.json"):
        shutil.copy(RULES_DIR / name, d / name)
    for name in ("A.json", "B.json"):
        shutil.copy(RULES_DIR / "shippers" / name, d / "shippers" / name)
    # 결과물 묶음은 이 테스트의 관심 밖(가벼운 가짜)
    monkeypatch.setattr(versions, "_snapshot", lambda sid: {"history": {"columns": [], "rows": []}})
    yield d
    get_settings.cache_clear()


def _row(rid: str, model: str, final_name: str | None = None) -> HistoryRow:
    """같은 모선·제조업소·재질의 가상 행(한 신고건으로 묶일 수 있게)."""
    r = HistoryRow(row_id=rid, shipper_id="A", model=model)
    r.set_ai(C_BL, "BLPERIOD01")
    r.set_ai(C_CARGO, "26TESTCARGO0000001")
    r.set_ai(C_MAKER, "가상제조 (TESTFAC01)")
    r.set_ai(C_MATERIAL, "금속제")
    r.set_ai(C_NAME_KO, "가상 냄비")
    if final_name:
        r.cells[C_NAME_KO].final_value = final_name
    return r


def _dump_rows() -> str:
    return json.dumps(
        [r.model_dump(mode="json") for r in work_db.list_rows("A")],
        sort_keys=True,
        ensure_ascii=False,
    )


def _dump_decls() -> str:
    return json.dumps(
        [d.model_dump(mode="json") for d in work_db_more.list_declarations("A")], sort_keys=True
    )


def _group_now() -> None:
    from app.a1_history.groups.service import recompute

    recompute("A")


def _change(rules_dir, data: dict) -> dict:
    s = shippers.save_shipper_tracked("A", data, rules_dir)
    return versions.record_change("A", s.before, s.after, s.previous_rules_since, None)


def _patch_api_rules(monkeypatch, rules_dir) -> None:
    real = shippers.save_shipper_tracked
    monkeypatch.setattr(
        shippers, "save_shipper_tracked", lambda sid, data: real(sid, data, rules_dir)
    )


# --- 공개 함수(규칙 기간 판정) ---
def test_period_helpers(rules):
    old_row = SimpleNamespace()  # 행 칸 rule_since가 아직 없는 행 = 기록 전 기간
    assert engine.current_rules_since("A") is None
    assert engine.in_current_period("A", old_row)  # 규칙을 바꾼 적이 없으면 같은 기간
    _change(rules, {"color_check": not get_rules("A", rules).model_dump()["color_check"]})
    since = engine.current_rules_since("A")
    assert since and since == overrides.entry("A")["rules_since"]
    new_row = SimpleNamespace(rule_since=since)
    assert not engine.in_current_period("A", old_row)  # 변경 전 행 → 이전 기간
    assert engine.in_current_period("A", new_row)
    cur, old = engine.split_by_period("A", [old_row, new_row])
    assert cur == [new_row] and old == [old_row]
    assert engine.period_key(old_row) == "" and engine.period_key(new_row) == since


# --- JUJ 경로: 설정 저장은 기존 행을 다시 계산하지 않음 ---
def test_settings_save_keeps_existing_rows_and_declarations(rules, monkeypatch):
    from fastapi.testclient import TestClient

    from app.a1_history.rows import service as rows_service
    from app.main import app

    work_db.save_rows([_row("r1", "M-1", final_name="담당자 이름"), _row("r2", "M-2")])
    _group_now()
    rows_before, decls_before = _dump_rows(), _dump_decls()
    assert json.loads(decls_before)  # 신고건이 있는 상태에서 시작

    def must_not_run(*_a, **_k):
        raise AssertionError("설정 저장이 기존 행을 다시 계산하면 안 됨")

    monkeypatch.setattr(rows_service, "rebuild_all", must_not_run)
    monkeypatch.setattr(rows_service, "rejudge", must_not_run)
    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    _patch_api_rules(monkeypatch, rules)

    r = TestClient(app).put(
        "/api/settings/shippers/A",
        json={"settings": {"max_rows_per_declaration": 1, "product_name_with_model": True}},
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["applies_to"] == "new_rows" and "rebuilt" not in body
    # 시작일 미상도 core로 간다(12/05). 자동 테스트는 로그인을 꺼서 토큰이 없으므로 core 보관함(PC)에 남는다
    assert body["rule_version"]["status"] == versions.QUEUED
    assert get_rules("A", rules).max_rows_per_declaration == 1  # 새 규칙은 저장됨
    assert _dump_rows() == rows_before  # 값·판단·신고건 번호·final_value 그대로
    assert _dump_decls() == decls_before
    assert work_db.get_row("r1").cells[C_NAME_KO].final_value == "담당자 이름"


def test_past_records_not_changed_by_later_changes(rules):
    _change(rules, {"color_check": not get_rules("A", rules).model_dump()["color_check"]})
    first = rule_versions._read_pending()[
        0
    ]  # 토큰 없음 → core 보관함(시작일 미상, 12/05부터 core로)
    assert first["start_unknown"] is True and held.read_all() == []
    _change(rules, {"max_rows_per_declaration": 3})
    _change(rules, {"max_rows_per_declaration": 4})
    assert rule_versions._read_pending()[0] == first  # 앞선 기록(규칙·결과물)은 그대로


# --- 새 규칙 기간의 행에는 새 규칙 ---
def test_new_rows_follow_new_rules(rules):
    _change(rules, {"max_rows_per_declaration": 1})
    now = current_rules_since(
        "A"
    )  # 새 행은 build_rows가 지금 기간을 적는다(KHS 12/04) — 여기서는 직접
    work_db.save_rows(
        [r.model_copy(update={"rule_since": now}) for r in (_row("n1", "M-1"), _row("n2", "M-2"))]
    )  # 변경 뒤 새로 생긴 행
    _group_now()
    decl_of = {r.row_id: r.declaration_id for r in work_db.list_rows("A")}
    assert decl_of["n1"] and decl_of["n2"] and decl_of["n1"] != decl_of["n2"]  # 최대 1행 규칙 적용


# --- KHS·LSY 경로: 묶음(LSY #45 + KHS rule_since 12/04)과 재판단(KHS rejudge 12/04) 모두 반영 ---
def test_regroup_after_change_keeps_old_declarations(rules):
    work_db.save_rows([_row("r1", "M-1"), _row("r2", "M-2"), _row("r3", "M-3")])
    _group_now()
    before = {r.row_id: r.declaration_id for r in work_db.list_rows("A")}
    assert len(set(before.values())) == 1  # 한 신고건
    _change(rules, {"max_rows_per_declaration": 1})
    _group_now()  # 업로드·행 수정·삭제·이동·새로고침 등 거의 모든 동작 뒤에 불린다
    after = {r.row_id: r.declaration_id for r in work_db.list_rows("A")}
    assert after == before


def test_rows_of_different_periods_not_in_one_declaration(rules):
    work_db.save_rows([_row("old1", "M-1")])
    _group_now()
    _change(rules, {"color_check": not get_rules("A", rules).model_dump()["color_check"]})
    new1 = _row("new1", "M-2").model_copy(update={"rule_since": current_rules_since("A")})
    work_db.save_rows([new1])  # 변경 뒤 같은 모선·제조업소·재질
    _group_now()
    d = {r.row_id: r.declaration_id for r in work_db.list_rows("A")}
    assert d["new1"] and d["old1"] != d["new1"]  # 새 행은 묶이되, 이전 기간 행과는 따로


def test_rejudge_after_change_keeps_old_rows(rules):
    from app.a1_history.rows import service as rows_service

    work_db.save_rows([_row("r1", "M-1")])
    _group_now()
    before = work_db.get_row("r1").model_dump(mode="json")
    _change(rules, {"product_name_with_model": not get_rules("A", rules).product_name_with_model})
    rows_service.rejudge("A")  # 탭 4 [다시 판단]·새로고침·등록 정보 변경·칸 수정 뒤에 불린다
    after = work_db.get_row("r1").model_dump(mode="json")
    assert (
        after["cells"] == before["cells"] and after["status"] == before["status"]
    )  # 판단 결과 그대로
