"""세트 상품 재질 구분별 행 나누기 스위치(split_row_by_spec_class, 팀원 요청 12/10). 담당: JUJ

- 정의·기본값(false)·A사·B사 false(B사: PR #89 LSY 요청 12/11 — 세트는 실적접수번호 칸 안에서 맞춤)·저장/재조회·거절.
- 예전 설정(키 없음)은 false로 읽는다. 기존 신규 화주의 미설정 목록에 키를 끼워 넣지 않는다.
- 새로 등록한 화주도 미설정이 아니라 false 확정 상태로 시작한다(catalog never_unset, 팀원 결정 12/10).
  이미 미설정 목록에 들어간 화주는 그 키만 정리(false 또는 저장값). 다른 업무 규칙은 미설정 정책(12/08) 그대로.
- 시험 실행 결과에 스위치 상태·세트 나눔 행 수, 규칙 변경 비교·버전 기록에 키가 들어간다.
- 실제 행 나누기는 LSY a3_judge/spec_split(같은 키). 꺼져 있으면 지금처럼 한 행 + 확인 표시.
세트 행은 LSY 테스트와 같은 가상 성적서 검체(부위 3개 → 구분 2개)로만 만든다. 임시 rules·DATA_DIR(conftest 격리).
"""

import json
import shutil

import pytest

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_batch import judge_rows
from app.a3_judge.spec_split import service as spec_split
from app.a4_settings.dry_run import service as dry
from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import overrides, service
from app.a4_settings.shippers.tests.new_shipper import configure
from app.a4_settings.versions import service as versions
from app.core.errors import AppError
from app.core.schema.history import C_MATERIAL, C_NAME_EN, C_RECORD, C_SPEC, HistoryRow
from app.core.schema.record import Record, SamplePart

KEY = "split_row_by_spec_class"
LABEL = "세트 상품 재질 구분별 행 나누기"


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _values(sid, rules) -> dict:
    return dict(service.get_shipper(sid, rules)["settings"])


# ── 세트 행(LSY spec_split 테스트와 같은 가상 자료) ──────────────────────
def _set_row() -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="T", model="M1")
    r.set_ai(C_NAME_EN, "STONEWARE (MERINGUE BABY)")
    r.set_ai(C_MATERIAL, "도자기제")
    r.set_ai(C_RECORD, "202400000001 (2024.01.02)")
    r.cells[C_MATERIAL].final_value = "도자기제"
    r.cells[C_RECORD].final_value = "202400000001 (2024.01.02)"
    return r


def _judge(settings) -> list[HistoryRow]:
    rows = [_set_row()]
    ctx = JudgeContext(settings=settings, history=rows, products={})
    ctx.records = [
        Record(
            record_no="202400000001",
            materials=["도자기제"],
            sample_parts=[
                SamplePart(part="MERINGUE BOWL (2.5 이상)", material="도자기제"),
                SamplePart(part="MERINGUE PLATE (2.5 미만)", material="도자기제"),
                SamplePart(part="MERINGUE SPOON (2.5 미만)", material="도자기제"),
            ],
        )
    ]
    return judge_rows(rows, ctx)


def _shape(rows: list[HistoryRow]) -> list[tuple]:
    return [(r.row_id, r.parent_row_id, r.text(C_SPEC), r.text(C_NAME_EN)) for r in rows]


# ── 정의·기본값·A/B ─────────────────────────────────────────────────
def test_catalog_definition_and_default(rules):
    idx = service.rule_index(service.catalog(rules))
    r = idx[KEY]
    assert r["type"] == "bool" and r["label"] == LABEL
    assert r["description"] == (
        "한 제품에 깊이·용도가 다른 구성품(볼·접시 등)이 있으면 재질 구분마다 한 행으로 나눕니다."
    )
    group = next(
        g for g in service.catalog(rules)["groups"] if any(x["key"] == KEY for x in g["rules"])
    )
    assert group["id"] == "grouping"  # 신고 묶음 규칙 근처(LSY 요청 12/10)
    assert group["rules"][-1]["key"] == KEY  # 신고 묶음 규칙 끝
    assert service.default(rules)[KEY] is False
    assert spec_split.SETTING_KEY == KEY  # LSY 행 나누기 로직과 같은 키


def test_a_off_b_off(rules):
    """A사 false, B사 false(PR #89 LSY 요청 12/11: 세트는 행을 나누지 않고 실적접수번호 칸 안에서 맞춤). 파일에 명시."""
    for sid, want in (("A", False), ("B", False)):
        s = engine.get_rules(sid, rules)
        assert getattr(s, KEY) is want
        assert _values(sid, rules)[KEY] is want
        raw = json.loads((rules / "shippers" / f"{sid}.json").read_text(encoding="utf-8"))
        assert raw[KEY] is want


# ── 저장·재조회·거절 ───────────────────────────────────────────────
def test_save_reload_and_reject(rules):
    v = _values("A", rules)
    v[KEY] = True
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[KEY] is True
    assert getattr(engine.get_rules("A", rules), KEY) is True
    assert (
        overrides.load()["shippers"]["A"]["values"][KEY] is True
    )  # 화면 저장 = DATA_DIR(저장소 파일은 그대로)
    raw = json.loads((rules / "shippers" / "A.json").read_text(encoding="utf-8"))
    assert raw[KEY] is False
    v[KEY] = False
    service.save_shipper("A", v, rules)
    assert _values("A", rules)[KEY] is False
    for bad in ("true", 1, None, []):
        v[KEY] = bad
        with pytest.raises(AppError):
            service.save_shipper("A", v, rules)


# ── 예전 설정 호환 ─────────────────────────────────────────────────
def test_missing_key_reads_false(rules):
    """키가 없는 예전 기본값·화주 파일·PC 저장본이어도 false(지금 동작 그대로)."""
    for p in (rules / "default.json", rules / "shippers" / "A.json"):
        data = json.loads(p.read_text(encoding="utf-8"))
        data.pop(KEY, None)
        p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    store = overrides.load()
    store["shippers"]["A"] = {"values": {"color_check": True}}  # 예전 PC 저장본(키 없음)
    overrides.save(store)
    s = engine.get_rules("A", rules)
    assert bool(getattr(s, KEY, False)) is False
    assert spec_split.enabled(JudgeContext(settings=s, history=[], products={})) is False


def test_existing_new_shipper_is_not_made_unset(rules):
    """키를 넣기 전에 등록한 화주(미설정 목록에 이 키 없음)는 미설정으로 되돌리지 않고 false로 읽는다."""
    sid = service.create_shipper("TEST000000011", "가상 상사", rules)["settings"]["shipper_id"]
    entry = overrides.entry(sid)
    store = overrides.load()
    store["shippers"][sid]["unset"] = [
        k for k in entry["unset"] if k != KEY
    ]  # 키를 넣기 전 등록 상태
    overrides.save(store)
    configure(sid, rules)
    assert KEY not in engine.unset_keys(sid)
    assert _values(sid, rules)[KEY] is False
    assert getattr(engine.get_rules(sid, rules), KEY) is False  # 처리도 막히지 않음


def _blocked_keys(sid, rules) -> list[str]:
    with pytest.raises(engine.SettingsIncomplete) as e:
        engine.get_rules(sid, rules)
    return e.value.keys


def _screen_save(sid, rules, **changes) -> dict:
    """화면처럼: 지금 값 전체 + 아직 안 고른 키 목록(changes에 준 키는 고른 것)."""
    out = service.get_shipper(sid, rules)
    values = {**out["settings"], **changes}
    rest = [k for k in out["unset_keys"] if k not in changes]
    service.save_shipper(sid, values, rules, unset=rest)
    return service.get_shipper(sid, rules)


def test_new_shipper_starts_false_not_unset(rules):
    """새 화주: 이 키만 미설정이 아니라 false 확정 상태로 시작. 다른 업무 규칙은 미설정 그대로."""
    assert KEY in engine.never_unset_keys(rules)
    sid = service.create_shipper("TEST000000012", "새 상사", rules)["settings"]["shipper_id"]
    assert KEY not in overrides.entry(sid)["unset"]  # 등록 때부터 목록에 없다
    out = service.get_shipper(sid, rules)
    assert KEY not in out["unset_keys"] and out["settings"][KEY] is False
    others = set(service.rule_index(service.catalog(rules))) - {KEY}
    assert set(out["unset_keys"]) == others  # 다른 규칙은 모두 미설정
    blocked = _blocked_keys(sid, rules)
    assert (
        KEY not in blocked and set(blocked) == others
    )  # 이 키 때문에 막히지 않고, 다른 미설정은 계속 막음

    again = _screen_save(sid, rules, inbox=True)  # 다른 항목 하나만 고른 저장 → 재조회
    assert again["settings"][KEY] is False and KEY not in again["unset_keys"]
    assert "inbox" not in again["unset_keys"]
    assert KEY not in _blocked_keys(
        sid, rules
    )  # 다른 미설정이 남아 있어 여전히 막힘(이 키 때문은 아님)

    configure(sid, rules)  # 나머지 규칙을 모두 고름
    assert getattr(engine.get_rules(sid, rules), KEY) is False  # 처리 진행, 값 false
    overrides.load()  # 새로고침(파일에서 다시 읽기)
    assert service.get_shipper(sid, rules)["settings"][KEY] is False


def test_new_shipper_turn_on_keeps_true(rules):
    sid = service.create_shipper("TEST000000013", "켬 상사", rules)["settings"]["shipper_id"]
    again = _screen_save(sid, rules, **{KEY: True})
    assert again["settings"][KEY] is True and KEY not in again["unset_keys"]
    assert overrides.entry(sid)["values"][KEY] is True
    assert KEY not in _blocked_keys(sid, rules)  # 다른 미설정 차단은 유지
    configure(sid, rules)  # 다른 규칙을 다 골라도 켠 값은 그대로
    assert getattr(engine.get_rules(sid, rules), KEY) is True
    assert service.get_shipper(sid, rules)["settings"][KEY] is True


def test_already_unset_key_is_cleaned_to_false(rules):
    """어제 방식으로 등록돼 미설정 목록에 이 키가 들어간 화주: 그 키만 false로 정리, 다른 미설정·값은 그대로."""
    sid = service.create_shipper("TEST000000014", "어제 상사", rules)["settings"]["shipper_id"]
    store = overrides.load()
    entry = store["shippers"][sid]
    entry["unset"] = sorted({*entry["unset"], KEY} - {"inbox"})  # 이 키 포함, inbox는 이미 고름
    entry["values"] = {"inbox": False}
    overrides.save(store)

    out = service.get_shipper(sid, rules)
    assert KEY not in out["unset_keys"] and out["settings"][KEY] is False
    assert KEY not in _blocked_keys(sid, rules)
    assert out["settings"]["inbox"] is False and "inbox" not in out["unset_keys"]
    others_before = set(out["unset_keys"])

    t = service.save_shipper_tracked(
        sid,
        {**out["settings"], "photo_color_required": True},
        rules,
        unset=[k for k in out["unset_keys"] if k != "photo_color_required"],
    )
    stored = overrides.entry(sid)
    assert KEY not in stored["unset"]  # 저장하면 목록에서도 지워짐
    assert set(stored["unset"]) == others_before - {"photo_color_required"}  # 다른 미설정은 그대로
    assert stored["values"] == {
        "inbox": False,
        "photo_color_required": True,
    }  # 이 키 값은 넣지 않음(기본 false)
    changed = versions.changed_list(
        versions.rules_of(t.before, t.before_unset), versions.rules_of(t.after, t.after_unset)
    )
    assert KEY not in {c["key"] for c in changed}  # 정리만으로 '규칙 변경'이 되지 않는다


def test_cleanup_keeps_explicit_saved_value(rules):
    """명시적으로 저장한 값은 덮지 않는다(목록에 키가 남아 있어도 저장값 true 그대로)."""
    sid = service.create_shipper("TEST000000015", "저장 상사", rules)["settings"]["shipper_id"]
    store = overrides.load()
    store["shippers"][sid]["unset"] = sorted({*store["shippers"][sid]["unset"], KEY})
    store["shippers"][sid]["values"] = {KEY: True}
    overrides.save(store)
    assert service.get_shipper(sid, rules)["settings"][KEY] is True
    configure(sid, rules)
    assert getattr(engine.get_rules(sid, rules), KEY) is True


# ── 규칙 변경 비교·버전 기록 ───────────────────────────────────────
def test_version_compare_includes_switch(rules):
    v = _values("A", rules)
    v[KEY] = True
    t = service.save_shipper_tracked("A", v, rules)
    changed = versions.changed_list(versions.rules_of(t.before), versions.rules_of(t.after))
    assert {"key": KEY, "before": False, "after": True} in changed
    assert versions.rules_of(t.after)[KEY] is True  # 버전 기록 rules에 그대로 들어간다


def test_unrelated_save_does_not_list_switch(rules):
    """키를 새로 넣었다고 다른 설정 저장 때 '바뀐 규칙'으로 잡히지 않는다."""
    v = _values("A", rules)
    v["color_check"] = True
    t = service.save_shipper_tracked("A", v, rules)
    changed = versions.changed_list(versions.rules_of(t.before), versions.rules_of(t.after))
    assert [c["key"] for c in changed] == ["color_check"]


# ── false = 기존 동작, true = LSY 로직 연결 ──────────────────────────
def test_off_keeps_existing_row_behavior(rules):
    """A사 설정(false)과 키가 아예 없는 설정의 판단 결과가 같다: 한 행 + 재질 구분 여럿(확인 표시 없음, SAMC 답 12/10)."""
    no_key = engine.merge_rules({}, {}, "T")
    assert not hasattr(no_key, KEY) or getattr(no_key, KEY) is False
    want = _shape(_judge(no_key))
    for sid in ("A", "B"):
        out = _judge(engine.get_rules(sid, rules))
        assert _shape(out) == want
        assert len(out) == 1 and " / " in out[0].text(C_SPEC)
        # SAMC 답(12/10): 세트 'A / B'는 정상 신고 방식 → 확인 표시 없음(LSY 9963132, KHS 요청 12/11)
        assert out[0].cells[C_SPEC].flag == "ok"


def test_on_uses_spec_split_logic(rules):
    v = _values("A", rules)
    v[KEY] = True
    service.save_shipper("A", v, rules)
    out = _judge(engine.get_rules("A", rules))
    assert len(out) == 2 and out[1].parent_row_id == "r1"
    assert [r.text(C_SPEC) for r in out] == ["깊이 2.5cm 이상", "깊이 2.5cm 미만"]


# ── 시험 실행 표시 ────────────────────────────────────────────────
def test_dry_run_shows_switch_state(rules, monkeypatch):
    """서류 대신 같은 세트 행을 판단하게 바꿔, 시험 실행 응답에 스위치 상태·나뉜 행 수가 나오는지 본다(저장 없음)."""
    monkeypatch.setattr(dry, "pick_docs", lambda sid, bl: (["가상 서류"], "가상 세트 행"))
    monkeypatch.setattr(dry, "simulate", lambda sid, docs, settings: _judge(settings))
    monkeypatch.setattr(dry, "get_rules", lambda sid: engine.get_rules(sid, rules))
    monkeypatch.setattr(dry, "validate", lambda data: service.validate(data, rules))
    monkeypatch.setattr(dry, "catalog", lambda: service.catalog(rules))

    out = dry.dry_run("A", {KEY: True})
    sw = next(s for s in out["switches"] if s["key"] == KEY)
    assert sw == {
        "key": KEY,
        "label": LABEL,
        "before": False,
        "after": True,
        "split_rows": {"before": 0, "after": 1},
    }
    assert out["row_count"] == {"before": 1, "after": 2}
    assert any(c["key"] == KEY for c in out["changed"])
    after_rows = [x for d in out["after"] for x in d["rows"]]
    assert any(x.startswith("└ ") and "깊이 2.5cm 미만" in x for x in after_rows)
    assert _values("A", rules)[KEY] is False  # 시험 실행은 저장하지 않는다

    same = dry.dry_run("A", {})  # 바꾸지 않아도 상태는 보인다
    sw = next(s for s in same["switches"] if s["key"] == KEY)
    assert (sw["before"], sw["after"], sw["split_rows"]) == (
        False,
        False,
        {"before": 0, "after": 0},
    )
    off = dry.dry_run("B", {})  # B사도 꺼진 상태(PR #89): 세트 행을 나누지 않는다
    sw = next(s for s in off["switches"] if s["key"] == KEY)
    assert (sw["before"], sw["after"], sw["split_rows"]) == (
        False,
        False,
        {"before": 0, "after": 0},
    )
