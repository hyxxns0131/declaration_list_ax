"""신규 화주 '미설정' 시작(12/08 요청). 담당: JUJ

- 새로 등록한 화주는 모든 업무 규칙이 미설정(unset_keys)으로 시작, 값은 None으로 보이고 기본값으로 다시 채우지 않는다.
- 미설정 ≠ 사용자가 고른 '사용 안 함'(false·빈 목록·빈칸·null 선택지). 저장·다시 조회해도 구분이 남는다.
- 처리용 get_rules·처리 함수는 미설정이 있으면 공통 기본값으로 대신하지 않고 SettingsIncomplete(409, 정할 항목 안내).
- 기존 화주(A·B, 미설정 목록이 없는 예전 등록 화주)는 바뀌지 않는다. 미설정으로 되돌릴 수도 없다.
가상 화주·임시 rules 폴더·임시 DATA_DIR만(conftest 격리).
"""

import shutil

import pytest
from fastapi.testclient import TestClient

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR, SettingsIncomplete
from app.a4_settings.shippers import overrides, service
from app.a4_settings.shippers.tests.new_shipper import configure


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _new(rules, code="TEST000000003", name="무역 상사") -> str:
    return service.create_shipper(code, name, rules)["settings"]["shipper_id"]


def _rule_keys(rules) -> set[str]:
    """미설정으로 시작하는 업무 규칙 키. never_unset 규칙(세트 행 나누기, 12/10)은 기본값으로 확정 상태라 뺀다."""
    return set(service.rule_index(service.catalog(rules))) - engine.never_unset_keys(rules)


def test_new_shipper_all_rules_unset_and_empty(rules):
    sid = _new(rules)
    out = service.get_shipper(sid, rules)
    assert set(out["unset_keys"]) == _rule_keys(rules)
    s = out["settings"]
    for k in _rule_keys(rules):
        assert s[k] is None, k  # 체크·라디오·드롭다운·숫자·글자·순서·받는 서류·표 모두 빈 값
    assert overrides.entry(sid)["values"] == {}


def test_partial_save_keeps_rest_unset_after_reload(rules):
    sid = _new(rules)
    out = service.get_shipper(sid, rules)
    s = dict(out["settings"])
    s["inbox"] = True
    rest = [k for k in out["unset_keys"] if k != "inbox"]
    service.save_shipper(sid, s, rules, unset=rest)  # 화면처럼: 전체 값 + 아직 안 고른 키 목록
    again = service.get_shipper(sid, rules)
    assert again["settings"]["inbox"] is True and "inbox" not in again["unset_keys"]
    assert set(again["unset_keys"]) == _rule_keys(rules) - {"inbox"}
    assert all(
        again["settings"][k] is None for k in again["unset_keys"]
    )  # 기본값으로 다시 채우지 않음


def test_explicit_off_is_different_from_unset(rules):
    sid = _new(rules)
    explicit = {
        "group_by_vessel": False,  # 체크박스 '사용 안 함'
        "required_docs": [],  # 받는 서류 '선택 없음'
        "max_rows_per_declaration": None,  # 숫자 '제한 없음'
        "history_diff_column": None,  # 드롭다운의 null 선택지('기본값 사용')
        "photo_color_products": "",  # 글자 '비워 둠'
        "record_spec_overrides": [],  # 표 '빈 목록'
        "sort_by": [],
    }
    out = service.get_shipper(sid, rules)
    s = {**out["settings"], **explicit}
    rest = [k for k in out["unset_keys"] if k not in explicit]
    service.save_shipper(sid, s, rules, unset=rest)
    again = service.get_shipper(sid, rules)
    for k, v in explicit.items():
        assert k not in again["unset_keys"], k
        assert again["settings"][k] == v, k
    assert "group_by_maker" in again["unset_keys"]  # 고르지 않은 것은 그대로 미설정


def test_cannot_mark_chosen_without_value(rules):
    """목록에서만 빼고 값을 안 보내면(기본값이 쓰이게 되므로) 미설정으로 남는다."""
    sid = _new(rules)
    service.save_shipper(sid, {}, rules, unset=[])
    assert set(service.get_shipper(sid, rules)["unset_keys"]) == _rule_keys(rules)


def test_processing_blocked_while_unset_and_guides(rules):
    from app.a3_judge.grouping.service import declarations_for

    sid = _new(rules)
    with pytest.raises(SettingsIncomplete) as e:
        engine.get_rules(sid, rules)
    assert e.value.status == 409 and e.value.code == "settings_incomplete"
    assert "화주설정에서 먼저 정해 주세요" in e.value.message and "받는 서류" in e.value.message
    with pytest.raises(SettingsIncomplete):
        declarations_for(sid, [])  # 처리 함수(신고건 나누기)도 기본값으로 진행하지 않음
    assert (
        engine.folder_search_basis(sid, rules) is None
    )  # 자료 폴더 기준 미설정 = 설정 필요(검색 안 함)


def test_processing_api_returns_409_with_guide(rules, monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "false")
    from app.core.config import get_settings

    get_settings.cache_clear()
    from app.main import app

    sid = service.create_shipper("TEST000000004", "무역 둘째")["settings"]["shipper_id"]
    c = TestClient(app)
    r = c.post(f"/api/settings/shippers/{sid}/dry-run", json={"settings": {}})
    assert r.status_code == 409
    assert r.json()["error"]["code"] == "settings_incomplete"
    assert c.get(f"/api/settings/shippers/{sid}").status_code == 200  # 설정 화면 조회는 됨
    get_settings.cache_clear()


def test_after_all_chosen_processing_uses_chosen_values(rules):
    sid = _new(rules)
    configure(sid, rules, group_by_vessel=False, required_docs=["CI"])
    r = engine.get_rules(sid, rules)
    assert r.group_by_vessel is False and r.required_docs == ["CI"]
    assert service.get_shipper(sid, rules)["unset_keys"] == []


def test_first_choice_is_rule_change(rules):
    sid = _new(rules)
    created = engine.current_rules_since(sid)
    assert created is not None  # 첫 규칙 기간(모두 미설정)의 시작 = 등록 시각(12/09)
    service.save_shipper(sid, {"inbox": False}, rules)
    assert engine.current_rules_since(sid) > created  # 미설정 → 값 = 규칙이 바뀐 저장(새 기간)


def test_existing_shippers_unchanged_and_cannot_be_unset(rules):
    before = {s: service.get_shipper(s, rules) for s in ("A", "B")}
    for s in ("A", "B"):
        assert before[s]["unset_keys"] == []
        engine.get_rules(s, rules)  # 처리 그대로
        service.save_shipper(s, dict(before[s]["settings"]), rules, unset=["inbox", "color_check"])
        after = service.get_shipper(s, rules)
        assert after["unset_keys"] == [] and after["settings"] == before[s]["settings"]


def test_old_style_registered_shipper_without_unset_list_unchanged(rules):
    """미설정 목록이 없는 예전 등록 화주는 지금처럼 공통 기본값 + 저장 값(바꾸지 않음)."""
    sid = _new(rules)
    store = overrides.load()
    store["shippers"][sid].pop(engine.UNSET)
    store["shippers"][sid]["values"] = {"inbox": False}
    overrides.save(store)
    r = engine.get_rules(sid, rules)
    assert r.inbox is False and r.required_docs == service.default(rules)["required_docs"]
    assert service.get_shipper(sid, rules)["unset_keys"] == []
