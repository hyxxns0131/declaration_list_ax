"""실적 고를 때 재질 구분 비교(record_spec_match): 정의·기본값·B사 값·저장·거절·이전 형식 호환·공개 값. 담당: JUJ (12/07)

근거: B기업실적 특이사항 '같은 재질도 제품·색상·규격 구분(깊이 2.5cm·용량 3L·가열조리용)마다 실적이 따로 있음'.
- 기존 규칙 same_record_same_spec은 두 동작(실적 고를 때 재질 구분 비교 + 같은 실적 이력 행의 재질 구분 따르기)을 함께 켠다.
  새 키는 앞의 것만 정하고, 뒤의 것(same_record_same_spec)은 건드리지 않는다.
- inherit = 기존 규칙 따름(지금 동작 그대로), same = 같은 구분 실적만, ignore = 안 봄. A사·새 화주 inherit, B사 same.
- 12/07 초안 형식(null·'any')도 읽고, 저장하면 inherit·ignore로 바꿔 둔다.
가상 화주(A사·B사)와 임시 rules 폴더·임시 DATA_DIR만 쓴다(conftest 격리). 드라이브·Supabase에 접속하지 않는다.
"""

import json
import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import overrides, service
from app.a4_settings.shippers.tests.new_shipper import configure
from app.a4_settings.versions import service as versions
from app.core.errors import AppError

KEY = "record_spec_match"


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _rule(rules) -> dict:
    cat = service.catalog(rules)
    return next(r for g in cat["groups"] for r in g["rules"] if r["key"] == KEY)


def _values(sid, rules) -> dict:
    return dict(service.get_shipper(sid, rules)["settings"])


def test_catalog_definition(rules):
    r = _rule(rules)
    assert r["type"] == "select" and r["label"] == "실적 고를 때 재질 구분 비교"
    assert [o["value"] for o in r["options"]] == ["inherit", "same", "ignore"]
    assert r["options"][0]["label"].startswith("기존 규칙 따름")
    assert engine.RECORD_SPEC_MATCH_VALUES == ("inherit", "same", "ignore")
    # 같은 묶음에 기존 규칙도 그대로 있다
    group = next(
        g for g in service.catalog(rules)["groups"] if any(x["key"] == KEY for x in g["rules"])
    )
    assert any(x["key"] == "same_record_same_spec" for x in group["rules"])
    assert service.default(rules)[KEY] == "inherit"


def test_b_compares_spec_without_touching_same_record_rule(rules):
    """B사 기본 설정: 실적 고를 때 재질 구분 비교 same. same_record_same_spec 값은 기본값 그대로(새 키가 바꾸지 않음)."""
    b = engine.get_rules("B", rules)
    assert engine.record_spec_match_mode(b) == "same"
    assert engine.record_spec_match("B", rules) is True
    assert b.same_record_same_spec is True  # 저장소 기본값 상속, 이번 작업에서 바꾸지 않음
    raw = json.loads((rules / "shippers" / "B.json").read_text(encoding="utf-8"))
    assert "same_record_same_spec" not in raw


def test_a_and_new_shipper_follow_existing_rule(rules):
    sid = service.create_shipper("TEST000000009", "C", rules)["settings"]["shipper_id"]
    with pytest.raises(engine.SettingsIncomplete):  # 12/08: 미설정이면 inherit로 대신하지 않음
        engine.record_spec_match(sid, rules)
    configure(sid, rules)  # 사용자가 기존 규칙 따름(inherit)을 직접 고름
    for s in ("A", sid):
        assert _values(s, rules)[KEY] == "inherit"
        assert (
            engine.record_spec_match(s, rules) == engine.get_rules(s, rules).same_record_same_spec
        )


@pytest.mark.parametrize(
    ("value", "same_record", "mode", "want"),
    [
        ("same", False, "same", True),  # 새 키가 정하면 기존 규칙과 따로
        ("ignore", True, "ignore", False),
        ("inherit", True, "inherit", True),  # 기존 규칙 따름
        ("inherit", False, "inherit", False),
        ("any", True, "ignore", False),  # 이전 형식 'any' = ignore
        (None, True, "inherit", True),  # 이전 형식 null = inherit
        (None, False, "inherit", False),
        ("모르는 값", True, "inherit", True),  # 읽을 때는 지금 동작 그대로
    ],
)
def test_record_spec_match_of(value, same_record, mode, want):
    s = engine.merge_rules(
        engine._load(RULES_DIR / "default.json"),
        {KEY: value, "same_record_same_spec": same_record},
        "T",
    )
    assert engine.record_spec_match_mode(s) == mode
    assert engine.record_spec_match_of(s) is want
    # 기존 규칙(같은 실적 이력 행의 재질 구분 따르기)은 새 키 때문에 바뀌지 않는다
    assert s.same_record_same_spec is same_record


def test_save_reload_and_reject(rules):
    v = _values("A", rules)
    v[KEY] = "same"
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[KEY] == "same"
    assert engine.record_spec_match("A", rules) is True
    v[KEY] = "ignore"
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[KEY] == "ignore"
    assert engine.record_spec_match("A", rules) is False
    v[KEY] = "inherit"
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[KEY] == "inherit"
    for bad in ("both", True, 1):
        v[KEY] = bad
        with pytest.raises(AppError):
            service.save_shipper("A", v, rules)


@pytest.mark.parametrize(("legacy", "new"), [(None, "inherit"), ("any", "ignore")])
def test_legacy_input_is_saved_in_new_form(rules, legacy, new):
    """이전 화면·저장본이 보낸 null·'any'는 거절하지 않고 지금 형식으로 바꿔 저장한다."""
    v = _values("B", rules)  # B사 기본 same → 바꾸는 저장
    v[KEY] = legacy
    service.save_shipper("B", v, rules)
    assert _values("B", rules)[KEY] == new
    stored = overrides.load()["shippers"]["B"]["values"]
    assert stored[KEY] == new


@pytest.mark.parametrize(("legacy", "new"), [(None, "inherit"), ("any", "ignore")])
def test_legacy_stored_value_reads_as_new_form(rules, legacy, new):
    """PC에 이전 형식으로 저장돼 있어도 재조회·규칙 비교는 지금 형식(같은 뜻이면 '바뀐 규칙'이 아님)."""
    store = overrides.load()
    store["shippers"]["A"] = {"values": {KEY: legacy}}
    overrides.save(store)
    assert _values("A", rules)[KEY] == new
    before = engine.get_rules("A", rules)
    after = engine.preview_rules("A", {KEY: new}, rules)
    assert versions.rules_of(before) == versions.rules_of(after)
