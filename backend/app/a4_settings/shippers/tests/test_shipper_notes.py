"""화주별 특이사항(shipper_notes, 서술형 메모): 화주마다 따로 저장·재조회, 규칙 버전·규칙 기간에 안 들어감, 길이 제한.
담당: JUJ (12/07). 가상 화주(A사·B사)와 임시 rules 폴더·임시 DATA_DIR만 쓴다(conftest 격리). 드라이브·Supabase 접속 없음.
"""

import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import service
from app.a4_settings.versions import service as versions
from app.core.errors import AppError

KEY = service.NOTES_KEY


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _values(sid, rules) -> dict:
    return dict(service.get_shipper(sid, rules)["settings"])


def test_meta_key_and_empty_default(rules):
    cat = service.catalog(rules)
    assert KEY in cat["meta_keys"]
    assert KEY not in service.rule_index(cat)  # 규칙(화면 규칙 영역)이 아니다
    assert service.default(rules)[KEY] == ""
    for s in ("A", "B"):
        assert _values(s, rules)[KEY] == ""


def test_each_shipper_keeps_its_own_note(rules):
    a, b = _values("A", rules), _values("B", rules)
    a[KEY] = "A사 메모: 부분품은 본품 모델로"
    service.save_shipper("A", a, rules)
    b[KEY] = "B사 메모: 규격마다 실적이 따로"
    service.save_shipper("B", b, rules)
    assert _values("A", rules)[KEY] == "A사 메모: 부분품은 본품 모델로"
    assert _values("B", rules)[KEY] == "B사 메모: 규격마다 실적이 따로"
    # 다른 설정값은 그대로
    assert engine.folder_search_basis("A", rules) == "model"
    assert engine.folder_search_basis("B", rules) == "record"
    # 비우면 기본(빈칸)으로
    a = _values("A", rules)
    a[KEY] = ""
    service.save_shipper("A", a, rules)
    assert _values("A", rules)[KEY] == ""
    assert _values("B", rules)[KEY] == "B사 메모: 규격마다 실적이 따로"


def test_note_only_save_is_not_a_rule_change(rules):
    """메모만 고쳐 저장하면 규칙이 그대로 → 새 규칙 기간(rules_since)·버전 기록이 생기지 않는다."""
    before_since = engine.current_rules_since("A")
    v = _values("A", rules)
    v[KEY] = "메모만 바꿈"
    saved = service.save_shipper_tracked("A", v, rules)
    assert versions.rules_of(saved.before) == versions.rules_of(saved.after)
    assert KEY not in versions.rules_of(saved.after)
    assert engine.current_rules_since("A") == before_since
    assert _values("A", rules)[KEY] == "메모만 바꿈"


def test_rule_change_with_note_records_only_rules(rules):
    v = _values("B", rules)
    v[KEY] = "메모"
    v["color_check"] = not v["color_check"]
    saved = service.save_shipper_tracked("B", v, rules)
    changed = versions.changed_list(versions.rules_of(saved.before), versions.rules_of(saved.after))
    assert [c["key"] for c in changed] == ["color_check"]


@pytest.mark.parametrize("bad", [123, None, ["x"], "가" * (service.NOTES_MAX + 1)])
def test_reject_bad_note(rules, bad):
    v = _values("A", rules)
    v[KEY] = bad
    with pytest.raises(AppError):
        service.save_shipper("A", v, rules)


def test_max_length_ok(rules):
    v = _values("A", rules)
    v[KEY] = "가" * service.NOTES_MAX
    service.save_shipper("A", v, rules)
    assert len(_values("A", rules)[KEY]) == service.NOTES_MAX


def test_line_breaks_and_blank_lines_kept(rules):
    """서술형 메모: 줄바꿈·빈 줄·앞 들여쓰기를 저장·재조회 때 그대로 둔다(다듬지 않음)."""
    text = "화주 특징: 자체 개발 제품\n\n- 부분품: 본품 모델로\n  (예외 있음)\n\n\n공장 코드: 과거 신고 코드\n"
    v = _values("A", rules)
    v[KEY] = text
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[KEY] == text
    assert _values("B", rules)[KEY] == ""  # 다른 화주에는 안 들어감
