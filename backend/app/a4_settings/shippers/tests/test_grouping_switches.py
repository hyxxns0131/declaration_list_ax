"""신고 묶음 조건 해제(12/07, HS 요청): 모선·제조사·재질·색상 모두 끌 수 있고, 저장·재조회·규칙 병합·버전 기록에 그대로 남는다.
담당: JUJ. 가상 화주(A사·B사)와 임시 rules 폴더·임시 DATA_DIR만 쓴다(conftest 격리). 드라이브·Supabase 접속 없음.
실제 신고 묶음 코드(a3_judge/grouping, LSY)의 반영은 LSY 연결 패치에서 따로 확인한다.
"""

import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import service
from app.a4_settings.versions import service as versions

KEYS = ("group_by_vessel", "group_by_maker", "group_by_material", "group_by_color")


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _values(sid, rules) -> dict:
    return dict(service.get_shipper(sid, rules)["settings"])


def test_catalog_has_no_locked_grouping_rule(rules):
    cat = service.catalog(rules)
    group = next(g for g in cat["groups"] if g["id"] == "grouping")
    by_key = {r["key"]: r for r in group["rules"]}
    for k in KEYS:
        assert k in by_key and by_key[k]["type"] == "bool"
        assert not by_key[k].get("fixed")
        assert "끌 수 없" not in by_key[k]["description"]
    assert [r["key"] for r in group["rules"]][:2] == ["group_by_vessel", "group_by_maker"]
    base = service.default(rules)
    assert base["group_by_vessel"] is True and base["group_by_maker"] is True


@pytest.mark.parametrize("key", KEYS)
@pytest.mark.parametrize("sid", ["A", "B"])
def test_turn_off_save_reload_and_merge(rules, sid, key):
    v = _values(sid, rules)
    v[key] = False
    saved = service.save_shipper_tracked(sid, v, rules)
    assert _values(sid, rules)[key] is False  # 재조회
    assert getattr(engine.get_rules(sid, rules), key) is False  # 실제 판단이 읽는 규칙
    # 규칙이 바뀐 저장 → 버전 기록 대상(바뀐 설정에 그 키만)
    changed = versions.changed_list(versions.rules_of(saved.before), versions.rules_of(saved.after))
    assert [c["key"] for c in changed] == [key] or getattr(saved.before, key) is False
    # 다시 켜면 기준값으로 돌아간다
    v = _values(sid, rules)
    v[key] = True
    service.save_shipper(sid, v, rules)
    assert getattr(engine.get_rules(sid, rules), key) is True


def test_other_shipper_unchanged(rules):
    v = _values("A", rules)
    v["group_by_maker"] = False
    v["group_by_vessel"] = False
    service.save_shipper("A", v, rules)
    b = engine.get_rules("B", rules)
    assert b.group_by_maker is True and b.group_by_vessel is True
