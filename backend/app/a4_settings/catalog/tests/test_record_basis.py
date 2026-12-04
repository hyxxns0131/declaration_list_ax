"""실적 구분 기준(catalog.combos record_basis) — 기존 규칙 2개를 한 칸으로 묶어 보여 주기(A안, 12/04). 담당: JUJ

- 새 설정 키를 만들지 않는다: 저장 값은 same_record_same_spec·color_check 그대로.
- 규격·색상 켬/끔 네 조합을 모두 선택지로 갖고, 저장·불러오기 뒤에도 그대로 남는다.
- 기본값(default.json)·기본 화주(A·B) 값은 바뀌지 않는다.
임시 DATA_DIR(conftest)만 쓰고 저장소 rules 파일은 읽기만. Supabase 접속 없음.
"""

import hashlib
import json
from itertools import product

import pytest

from app.a4_settings.engine.service import RULES_DIR, get_rules
from app.a4_settings.shippers import service
from app.core.config import get_settings

KEYS = ("same_record_same_spec", "color_check")


def _combo() -> dict:
    cat = service.catalog()
    return next(c for c in cat.get("combos", []) if c["id"] == "record_basis")


def _index(combo: dict, values: dict) -> int:
    """화면 RuleGroups.comboIndex와 같은 규칙: 두 값이 모두 켬/끔이고 맞는 선택지가 있으면 그 번호."""
    if not all(isinstance(values.get(k), bool) for k in combo["keys"]):
        return -1
    for i, o in enumerate(combo["options"]):
        if all(values[k] == o["values"][k] for k in combo["keys"]):
            return i
    return -1


def test_combo_is_display_only_over_existing_bool_rules():
    cat = service.catalog()
    combo = _combo()
    idx = service.rule_index(cat)
    assert tuple(combo["keys"]) == KEYS
    for k in KEYS:  # 기존 규칙 그대로(재질·실적 묶음, 켬/끔) — 정의 자리는 바꾸지 않음
        assert idx[k]["type"] == "bool"
        assert any(
            r["key"] == k for g in cat["groups"] if g["id"] == "material" for r in g["rules"]
        )
    # 화면 자리: DESIGN 7장처럼 맨 위 접수 영역(드라이브 접수 폴더 다음, 받는 서류 앞)
    assert combo["group"] == "intake" and any(g["id"] == "intake" for g in cat["groups"])
    assert "record_basis" not in service.known_keys(cat)  # 새 설정 키가 아님
    assert set(combo["parts"]) == set(KEYS)


def test_combo_has_all_four_combinations_once():
    combo = _combo()
    got = [tuple(o["values"][k] for k in KEYS) for o in combo["options"]]
    assert sorted(got) == sorted(product((False, True), repeat=2))  # 네 조합, 겹침 없음
    labels = {tuple(o["values"][k] for k in KEYS): o["label"] for o in combo["options"]}
    assert labels[(False, False)] == "제조사 + 재질"
    assert labels[(True, False)] == "제조사 + 재질 + 규격"
    assert labels[(False, True)] == "제조사 + 재질 + 색상"
    assert labels[(True, True)] == "제조사 + 재질 + 규격 + 색상"


def test_defaults_and_base_shippers_unchanged_and_shown():
    default = json.loads((RULES_DIR / "default.json").read_text(encoding="utf-8"))
    assert (default["same_record_same_spec"], default["color_check"]) == (True, True)
    combo = _combo()
    # 저장 값 없는 상태의 기본 화주 값 → 선택지 하나로 보인다(값은 그대로)
    a, b = get_rules("A").model_dump(), get_rules("B").model_dump()
    assert (a["same_record_same_spec"], a["color_check"]) == (True, False)
    assert (b["same_record_same_spec"], b["color_check"]) == (True, True)
    assert combo["options"][_index(combo, a)]["label"] == "제조사 + 재질 + 규격"
    assert combo["options"][_index(combo, b)]["label"] == "제조사 + 재질 + 규격 + 색상"


def test_unknown_value_is_not_guessed():
    combo = _combo()
    assert _index(combo, {"same_record_same_spec": None, "color_check": True}) == -1


@pytest.fixture()
def client(monkeypatch):
    from fastapi.testclient import TestClient

    from app.a4_settings.versions import service as versions
    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    monkeypatch.setattr(versions, "_snapshot", lambda sid: {"history": {"columns": [], "rows": []}})
    get_settings.cache_clear()
    before = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(RULES_DIR.rglob("*.json"))
    }
    yield TestClient(app)
    after = {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(RULES_DIR.rglob("*.json"))
    }
    assert after == before  # 저장소 rules 파일은 바뀌지 않음(저장은 DATA_DIR)


@pytest.mark.parametrize("sid", ["A", "B"])
def test_save_and_load_keep_each_of_four_combinations(client, sid):
    combo = _combo()
    for opt in combo["options"]:
        cur = client.get(f"/api/settings/shippers/{sid}").json()["settings"]
        r = client.put(f"/api/settings/shippers/{sid}", json={"settings": {**cur, **opt["values"]}})
        assert r.status_code == 200, r.text
        loaded = client.get(f"/api/settings/shippers/{sid}").json()["settings"]
        assert {k: loaded[k] for k in KEYS} == opt["values"]
        assert combo["options"][_index(combo, loaded)]["label"] == opt["label"]
        # 다른 규칙은 그대로
        assert {k: v for k, v in loaded.items() if k not in KEYS and k != "exceptions"} == {
            k: v for k, v in cur.items() if k not in KEYS and k != "exceptions"
        }
        assert (
            get_rules(sid).model_dump()[KEYS[0]] == opt["values"][KEYS[0]]
        )  # 판단 쪽이 읽는 값도 같음
