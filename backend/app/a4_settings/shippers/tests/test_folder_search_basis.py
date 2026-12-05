"""자료 폴더 검색 기준(folder_search_basis): 정의·조회·저장·재조회·잘못된 값 거절·공개 값. 담당: JUJ (12/05)

가상 화주(A사·B사)와 임시 rules 폴더·임시 DATA_DIR만 쓴다(conftest 격리). 드라이브·Supabase에 접속하지 않는다.
- 근거 자료를 찾는 방법(모델번호/실적번호)이며 '실적 구분 기준'(실적 비교 조건)과 다른 설정이다.
- 새 화주는 근거 없는 기본값 없이 None(= 화면 '설정 필요').
- 실제 폴더 검색 연결은 KHS·LSY 변경 요청이라 여기서는 저장·공개 값까지만 확인한다.
"""

import hashlib
import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import overrides, service
from app.core.errors import AppError

KEY = "folder_search_basis"


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _hash(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _new_shipper(rules) -> str:
    return service.create_shipper("TEST000000007", "C", rules)["settings"]["shipper_id"]


def test_catalog_definition_is_separate_from_record_basis(rules):
    cat = service.catalog(rules)
    intake = next(g for g in cat["groups"] if g["id"] == "intake")
    r = next(x for x in intake["rules"] if x["key"] == KEY)
    assert r["type"] == "select" and r["label"] == "자료 폴더 검색 기준"
    assert [(o["value"], o["label"]) for o in r["options"]] == [
        ("model", "모델번호"),
        ("record", "실적번호"),
    ]
    assert r["allow_unset"] is True and r["unset_label"] == "설정 필요"
    # 실적 구분 기준(표시 묶음)의 키가 아니다 — 서로 다른 설정
    basis = next(c for c in cat["combos"] if c["id"] == "record_basis")
    assert KEY not in basis["keys"]
    assert service.default(rules)[KEY] is None  # 공통 기본값 없음


def test_shipper_values_a_model_b_record_new_unset(rules):
    assert service.get_shipper("A", rules)["settings"][KEY] == "model"
    assert service.get_shipper("B", rules)["settings"][KEY] == "record"
    sid = _new_shipper(rules)
    assert service.get_shipper(sid, rules)["settings"][KEY] is None
    # 공개 값(다른 담당이 읽는 함수)
    assert engine.folder_search_basis("A", rules) == "model"
    assert engine.folder_search_basis("B", rules) == "record"
    assert engine.folder_search_basis(sid, rules) is None


def test_save_and_reload(rules):
    repo_before = {n: _hash(rules / "shippers" / n) for n in ("A.json", "B.json")}
    sid = _new_shipper(rules)

    service.save_shipper(sid, {KEY: "record"}, rules)
    service.save_shipper("B", {KEY: "model"}, rules)

    from app.core.config import get_settings

    get_settings.cache_clear()  # 다시 불러오기(재실행) 흉내
    assert service.get_shipper(sid, rules)["settings"][KEY] == "record"
    assert engine.folder_search_basis(sid, rules) == "record"
    assert engine.folder_search_basis("B", rules) == "model"
    assert engine.folder_search_basis("A", rules) == "model"  # 다른 화주 영향 없음
    assert overrides.entry("B")["values"] == {KEY: "model"}
    # 저장소 rules 파일은 바뀌지 않는다(화면 저장 값은 DATA_DIR)
    assert {n: _hash(rules / "shippers" / n) for n in repo_before} == repo_before

    # 기준(B.json)과 같은 값으로 되돌리면 저장 값에서 빠진다
    service.save_shipper("B", {KEY: "record"}, rules)
    assert KEY not in (overrides.entry("B")["values"] or {})


def test_unset_allowed_so_other_rules_can_be_saved(rules):
    """새 화주가 아직 고르지 않은 상태(None)로 다른 규칙을 저장해도 막지 않는다(화면은 '설정 필요' 유지)."""
    sid = _new_shipper(rules)
    service.save_shipper(sid, {KEY: None, "merge_spare_parts": True}, rules)
    got = service.get_shipper(sid, rules)["settings"]
    assert got[KEY] is None and got["merge_spare_parts"] is True


@pytest.mark.parametrize("bad", ["bl", "MODEL", "", 1, True, ["model"], {"v": "model"}])
def test_invalid_value_rejected_and_nothing_saved(rules, bad):
    before = overrides.entry("A")
    with pytest.raises(AppError) as e:
        service.save_shipper("A", {KEY: bad}, rules)
    assert e.value.code == "invalid_input" and "자료 폴더 검색 기준" in e.value.message
    assert overrides.entry("A") == before
    assert engine.folder_search_basis("A", rules) == "model"


def test_unknown_stored_value_reads_as_unset(rules):
    """저장 파일이 손상돼 모르는 값이 들어 있어도 공개 값은 None(설정 필요)으로 돌려준다."""
    store = overrides.load()
    store["shippers"].setdefault("B", {})["values"] = {KEY: "folder"}
    overrides.save(store)
    assert engine.folder_search_basis("B", rules) is None


def test_null_not_allowed_for_select_without_allow_unset(rules):
    """allow_unset이 없는 다른 고르기 칸은 지금처럼 비울 수 없다(기존 동작 유지)."""
    with pytest.raises(AppError):
        service.save_shipper("A", {"photo_submission_mode": None}, rules)


def test_api_get_save_reject(monkeypatch):
    from fastapi.testclient import TestClient

    from app.a4_settings.versions import service as versions
    from app.core.config import get_settings
    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    # 규칙 버전 기록은 이 테스트 대상이 아니다(Supabase 접속 없이)
    monkeypatch.setattr(versions, "record_change", lambda *a, **k: {"ok": False, "reason": "test"})
    c = TestClient(app)

    cat = c.get("/api/settings/rules").json()["catalog"]
    assert any(r["key"] == KEY for g in cat["groups"] for r in g["rules"])
    assert c.get("/api/settings/shippers/B").json()["settings"][KEY] == "record"

    ok = c.put("/api/settings/shippers/B", json={"settings": {KEY: "model"}})
    assert ok.status_code == 200 and ok.json()["settings"][KEY] == "model"
    assert c.get("/api/settings/shippers/B").json()["settings"][KEY] == "model"

    bad = c.put("/api/settings/shippers/B", json={"settings": {KEY: "bl"}})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_input"
    assert c.get("/api/settings/shippers/B").json()["settings"][KEY] == "model"
