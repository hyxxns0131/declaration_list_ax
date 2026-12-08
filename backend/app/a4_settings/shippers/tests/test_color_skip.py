"""화주 특이사항 카드(① 화주 특징 + ② 색상 비교)는 A사·B사(12/08). 담당: JUJ

- 화면 배치 스위치 color_skip_on_top(화주 설정 파일 전용 meta 키): A사·B사 true, 새 화주 false(기본).
  규칙이 아니라 규칙 버전·규칙 기간에 들어가지 않는다.
- ② '시험성적서 색상 비교를 하지 않음' = 기존 color_check를 뒤집은 것(새 키 없음). 체크 = false, 해제 = true.
- 공통 catalog의 실적 구분 기준(색상 포함 4개 선택지)은 그대로(새 화주용). 스위치가 켜진 화주(A사·B사) 화면만
  묶음에서 색상을 빼고(규격만 고르면 color_check는 그대로) 맨 위 체크박스 하나로 바꾼다(frontend RuleGroups.combosFor).
가상 화주(A사·B사), 임시 rules 폴더·임시 DATA_DIR만(conftest 격리). 드라이브·Supabase 접속 없음.
"""

import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import service
from app.a4_settings.versions import service as versions
from app.core.errors import AppError

KEY = "color_skip_on_top"


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _values(sid, rules) -> dict:
    return dict(service.get_shipper(sid, rules)["settings"])


def test_layout_switch_for_a_and_b_not_new(rules):
    cat = service.catalog(rules)
    assert KEY in cat["meta_keys"] and KEY not in service.rule_index(
        cat
    )  # 화면 배치 스위치(규칙 아님)
    assert "color_skip" not in service.known_keys(cat)  # 뒤집은 새 규칙 키를 만들지 않음
    assert service.default(rules)[KEY] is False
    assert _values("A", rules)[KEY] is True
    assert _values("B", rules)[KEY] is True
    sid = service.create_shipper("TEST000000009", "C", rules)["settings"]["shipper_id"]
    assert _values(sid, rules)[KEY] is False


def test_common_combo_keeps_four_choices_with_color(rules):
    combo = next(c for c in service.catalog(rules)["combos"] if c["id"] == "record_basis")
    assert combo["keys"] == ["same_record_same_spec", "color_check"]
    assert len(combo["options"]) == 4  # 새 화주는 기존 4개 선택지 그대로


def test_saved_color_values_unchanged(rules):
    # 저장값은 바꾸지 않음: A사 false → 체크됨(비교 안 함), B사 true → 체크 안 됨(비교함)
    assert _values("A", rules)["color_check"] is False
    assert _values("B", rules)["color_check"] is True
    assert _values("B", rules)["group_by_color"] is True  # '색상이 같아야 같은 신고'는 별개, 그대로


@pytest.mark.parametrize("sid", ["A", "B"])
def test_color_change_is_a_rule_change_and_reloads(rules, sid):
    """맨 위 체크박스로 바꾸는 값은 기존 color_check 그대로, 기존 저장·버전 흐름."""
    before_since = engine.current_rules_since(sid)
    v = _values(sid, rules)
    flipped = not v["color_check"]
    v["color_check"] = flipped
    saved = service.save_shipper_tracked(sid, v, rules)
    changed = versions.changed_list(versions.rules_of(saved.before), versions.rules_of(saved.after))
    assert [c["key"] for c in changed] == ["color_check"]
    assert engine.current_rules_since(sid) != before_since  # 새 규칙 기간
    assert _values(sid, rules)["color_check"] is flipped
    assert _values(sid, rules)["group_by_color"] is engine.get_rules(sid, RULES_DIR).group_by_color
    assert _values(sid, rules)[KEY] is True  # 배치 스위치는 그대로


def test_memo_only_save_keeps_rule_period(rules):
    before_since = engine.current_rules_since("A")
    v = _values("A", rules)
    v["shipper_notes"] = "OEM 제품 위주\n\n정밀검사 실적 관리 중심"
    saved = service.save_shipper_tracked("A", v, rules)
    assert versions.rules_of(saved.before) == versions.rules_of(saved.after)
    assert KEY not in versions.rules_of(saved.after)
    assert engine.current_rules_since("A") == before_since
    assert _values("A", rules)["color_check"] is False


def test_layout_switch_must_be_bool(rules):
    v = _values("A", rules)
    v[KEY] = "yes"
    with pytest.raises(AppError):
        service.save_shipper("A", v, rules)
