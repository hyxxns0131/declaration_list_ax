"""재질·실적 재질 구분 설정(12/07): ① 실적별 재질 구분 고정(record_spec_overrides) ② 성적서 기준으로 재질 구분 짐작
(spec_from_test_limits) ③ A사 재질 구분 선택지 제외(spec_option_exclude). 정의·기본값·검증·저장·재조회·규칙 버전·공개 함수.
담당: JUJ. 가상 화주(A사·B사)와 임시 rules 폴더·임시 DATA_DIR만(conftest 격리). 드라이브·Supabase 접속 없음.
"""

import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import service
from app.a4_settings.versions import service as versions
from app.core.errors import AppError

OV, LIM, EXCL = "record_spec_overrides", "spec_from_test_limits", "spec_option_exclude"


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _values(sid, rules) -> dict:
    return dict(service.get_shipper(sid, rules)["settings"])


def _row(record_no="202300000001", model="", material="", spec="깊이 2.5cm 미만") -> dict:
    return {"record_no": record_no, "model": model, "material": material, "spec": spec}


def test_catalog_order_and_defaults(rules):
    cat = service.catalog(rules)
    group = next(g for g in cat["groups"] if g["id"] == "material")
    keys = [r["key"] for r in group["rules"]]
    # 같은 실적 규칙 다음에 ①②③ 순서
    i = keys.index("same_record_same_spec")
    assert keys[i + 1 : i + 4] == [OV, LIM, "record_spec_match"]
    rule = {r["key"]: r for r in group["rules"]}
    assert rule[OV]["type"] == "spec_overrides" and rule[OV]["label"] == "실적별 재질 구분 고정"
    assert rule[LIM]["type"] == "bool" and rule[LIM]["label"] == "성적서 기준으로 재질 구분 짐작"
    assert (
        "납·카드뮴 기준 수치" in rule[LIM]["description"]
        and "확인 필요" in rule[LIM]["description"]
    )
    assert EXCL in cat["meta_keys"]
    # 화면 영역 순서는 그대로: 접수 → 행 구성 → 재질·실적 → 신고 묶음
    assert [g["id"] for g in cat["groups"]][:4] == ["intake", "rows", "material", "grouping"]
    for sid in ("A", "B"):
        v = _values(sid, rules)
        assert v[OV] == []  # A사 유리 실적 예외 등 미리 넣은 줄 없음
        assert v[LIM] is True


def test_overrides_save_reload_delete(rules):
    v = _values("A", rules)
    v[OV] = [
        _row(),
        _row("202300000002", model=" MODEL-1 ", material="유리제", spec="직접 적은 구분"),
    ]
    service.save_shipper("A", v, rules)
    got = _values("A", rules)[OV]
    assert got[1] == {
        "record_no": "202300000002",
        "model": "MODEL-1",  # 앞뒤 빈칸만 지움
        "material": "유리제",
        "spec": "직접 적은 구분",  # 선택지에 없어도(직접 입력) 저장
    }
    assert _values("B", rules)[OV] == []  # 다른 화주에는 안 들어감
    # 행 삭제
    v = _values("A", rules)
    v[OV] = v[OV][1:]
    service.save_shipper("A", v, rules)
    assert [r["record_no"] for r in _values("A", rules)[OV]] == ["202300000002"]
    # 모두 지우면 기본(빈 목록)으로
    v[OV] = []
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[OV] == []


@pytest.mark.parametrize(
    "bad",
    [
        "목록 아님",
        [_row(record_no="")],  # 실적접수번호 필수
        [_row(spec="  ")],  # 재질 구분 필수
        [{**_row(), "extra": "x"}],  # 모르는 칸
        [{**_row(), "model": 3}],
        [_row(spec="가" * 201)],
        [_row(), _row(spec="다른 값")],  # 같은 실적·모델·재질 줄 두 번
        ["줄 아님"],
    ],
)
def test_overrides_rejected(rules, bad):
    v = _values("A", rules)
    v[OV] = bad
    with pytest.raises(AppError):
        service.save_shipper("A", v, rules)


def test_overrides_and_limits_are_rule_changes(rules):
    v = _values("B", rules)
    v[OV] = [_row()]
    v[LIM] = False
    saved = service.save_shipper_tracked("B", v, rules)
    changed = versions.changed_list(versions.rules_of(saved.before), versions.rules_of(saved.after))
    assert sorted(c["key"] for c in changed) == [OV, LIM]
    assert engine.spec_from_test_limits_of(engine.get_rules("B", rules)) is False
    assert _values("B", rules)[LIM] is False


def test_spec_override_for_picks_most_specific():
    s = engine.merge_rules(
        engine._load(RULES_DIR / "default.json"),
        {
            OV: [
                _row("R1", spec="실적 전체"),
                _row("R1", model="M-1", spec="모델만"),
                _row("R1", model="M-1", material="유리제", spec="모델+재질"),
                _row("R2", material="도자기제", spec="재질만"),
            ]
        },
        "T",
    )
    pick = engine.spec_override_for
    assert pick(s, "R1")["spec"] == "실적 전체"
    assert pick(s, "R1", model="m-1")["spec"] == "모델만"  # 대소문자·빈칸 무시
    assert pick(s, "R1", model="M-1", material="유리제")["spec"] == "모델+재질"
    assert pick(s, "R1", model="M-2", material="유리제")["spec"] == "실적 전체"
    assert pick(s, "R2", material="도자기제")["spec"] == "재질만"
    assert pick(s, "R2", material="유리제") is None  # 적은 재질과 다르면 해당 없음
    assert pick(s, "R9") is None


def test_a_excludes_depth_over_option_but_keeps_saved_value(rules):
    a, b = engine.get_rules("A", rules), engine.get_rules("B", rules)
    over = "깊이 2.5cm 이상, 가열조리용"  # 공전 '액체를 채웠을 때 깊이가 2.5 cm 이상인 경우 · 가열조리용'
    assert engine.spec_option_excluded(a, over) is True
    assert engine.spec_option_excluded(a, "깊이 2.5cm 미만") is False
    assert engine.spec_option_excluded(a, "평판(액체 못 채움)") is False
    assert engine.spec_option_excluded(b, over) is False  # B사는 빼지 않음
    # 선택지에서만 뺀다: 이미 그 값을 적은 줄은 저장·재조회 그대로
    v = _values("A", rules)
    v[OV] = [_row(spec=over)]
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[OV][0]["spec"] == over
    assert _values("A", rules)[EXCL] == ["깊이 2.5cm 이상"]


def test_exclude_list_must_be_text_list(rules):
    v = _values("A", rules)
    v[EXCL] = "깊이 2.5cm 이상"
    with pytest.raises(AppError):
        service.save_shipper("A", v, rules)
