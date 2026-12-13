"""표의 구분 칸(history_diff_column): 정의·조회·저장·재조회·비움·잘못된 값 거절·공개 값. 담당: JUJ (12/07, LSY 요청)

가상 화주(A사·B사)와 임시 rules 폴더·임시 DATA_DIR만 쓴다(conftest 격리). 드라이브·Supabase에 접속하지 않는다.
- 값은 검역이력 열 이름 그대로(core/schema/history.py). 모델명만 뽑은 새 칸이 아니다.
- 비움(None) = '기본값 사용'. 그때의 기존 방식(자료 폴더 검색 기준으로 고르기)은 LSY가 표 쪽에서 적용한다.
- 실제 표 연결(FinalEditTable·groupDiff)은 LSY 담당이라 여기서는 저장·공개 값까지만 확인한다.
"""

import hashlib
import shutil

import pytest

from app.a4_settings.engine import service as engine
from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import overrides, service
from app.core.errors import AppError
from app.core.schema.history import C_NAME_EN, C_NAME_KO, C_RECORD

KEY = "history_diff_column"


@pytest.fixture()
def rules(tmp_path):
    path = tmp_path / "rules"
    shutil.copytree(RULES_DIR, path)
    return path


def _hash(p) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _rule(rules) -> dict:
    cat = service.catalog(rules)
    return next(r for g in cat["groups"] for r in g["rules"] if r["key"] == KEY)


def test_catalog_options_are_exact_history_columns(rules):
    r = _rule(rules)
    assert r["type"] == "select" and r["label"] == "표의 구분 칸"
    assert "검역이력·판단 수정 표 맨 앞에 보여줄 항목입니다." in r["description"]
    assert [o["value"] for o in r["options"]] == [None, C_NAME_KO, C_NAME_EN, C_RECORD]
    assert r["options"][0]["label"] == "기본값 사용"
    # 열 이름 그대로(스키마 상수와 같은 글자), 공개 함수의 허용 값과도 같다
    assert (C_NAME_KO, C_NAME_EN, C_RECORD) == (
        "한글 제품명(모델넘버)",
        "영문 제품명",
        "실적접수번호 (승인일)",
    )
    assert set(engine.HISTORY_DIFF_COLUMNS) == {o["value"] for o in r["options"]} - {None}
    # 모델명만 뽑은 값처럼 보이는 선택지가 없다
    assert not any(o["label"] in ("모델명", "모델번호", "모델 코드") for o in r["options"])
    assert service.default(rules)[KEY] is None


def test_a_b_and_new_shipper_are_unset(rules):
    """A·B사는 비움(지금 표시 방식 유지). 새 화주는 미설정(12/08): '기본값 사용'으로 대신하지 않고 안내."""
    sid = service.create_shipper("TEST000000008", "C", rules)["settings"]["shipper_id"]
    for s in ("A", "B"):
        assert service.get_shipper(s, rules)["settings"][KEY] is None
        assert engine.history_diff_column(s, rules) is None
    assert KEY in service.get_shipper(sid, rules)["unset_keys"]
    with pytest.raises(engine.SettingsIncomplete):
        engine.history_diff_column(sid, rules)
    service.save_shipper(sid, {KEY: None}, rules)  # 사용자가 '기본값 사용'을 직접 고름
    assert engine.history_diff_column(sid, rules) is None
    # 기존 자료 폴더 검색 기준은 그대로
    assert engine.folder_search_basis("A", rules) == "model"
    assert engine.folder_search_basis("B", rules) == "record"


@pytest.mark.parametrize("col", [C_NAME_KO, C_NAME_EN, C_RECORD])
def test_save_and_reload(rules, col):
    repo_before = {n: _hash(rules / "shippers" / n) for n in ("A.json", "B.json")}
    service.save_shipper("B", {KEY: col}, rules)

    from app.core.config import get_settings

    get_settings.cache_clear()  # 다시 불러오기(재실행) 흉내
    assert service.get_shipper("B", rules)["settings"][KEY] == col
    assert engine.history_diff_column("B", rules) == col
    assert engine.history_diff_column("A", rules) is None  # 다른 화주 영향 없음
    assert engine.folder_search_basis("B", rules) == "record"  # 자료 폴더 검색 기준과 따로
    assert overrides.entry("B")["values"] == {KEY: col}
    assert {n: _hash(rules / "shippers" / n) for n in repo_before} == repo_before


def test_clear_back_to_default(rules):
    """'기본값 사용'(비움)으로 되돌리면 None, 저장 값에서도 빠진다(기준과 같음)."""
    service.save_shipper("A", {KEY: C_RECORD}, rules)
    assert engine.history_diff_column("A", rules) == C_RECORD
    service.save_shipper("A", {KEY: None}, rules)
    assert service.get_shipper("A", rules)["settings"][KEY] is None
    assert engine.history_diff_column("A", rules) is None
    assert KEY not in (overrides.entry("A")["values"] or {})


@pytest.mark.parametrize(
    "bad",
    [
        "모델명",
        "한글 제품명",
        "실적접수번호",
        "B/L Number",
        "",
        "model",
        1,
        True,
        [C_NAME_KO],
        {"v": C_NAME_EN},
    ],
)
def test_invalid_value_rejected_and_nothing_saved(rules, bad):
    before = overrides.entry("B")
    with pytest.raises(AppError) as e:
        service.save_shipper("B", {KEY: bad}, rules)
    assert e.value.code == "invalid_input" and "표의 구분 칸" in e.value.message
    assert overrides.entry("B") == before
    assert engine.history_diff_column("B", rules) is None


def test_unknown_stored_value_reads_as_unset(rules):
    """저장 파일이 손상돼 모르는 값이 들어 있어도 공개 값은 None(기본값 사용)."""
    store = overrides.load()
    store["shippers"].setdefault("A", {})["values"] = {KEY: "모델명"}
    overrides.save(store)
    assert engine.history_diff_column("A", rules) is None


def test_api_get_save_clear_reject(monkeypatch):
    from fastapi.testclient import TestClient

    from app.a4_settings.versions import service as versions
    from app.core.config import get_settings
    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    get_settings.cache_clear()
    monkeypatch.setattr(versions, "record_change", lambda *a, **k: {"ok": False, "reason": "test"})
    c = TestClient(app)

    cat = c.get("/api/settings/rules").json()["catalog"]
    assert any(r["key"] == KEY for g in cat["groups"] for r in g["rules"])
    assert c.get("/api/settings/shippers/A").json()["settings"][KEY] is None

    ok = c.put("/api/settings/shippers/A", json={"settings": {KEY: C_NAME_EN}})
    assert ok.status_code == 200 and ok.json()["settings"][KEY] == C_NAME_EN
    assert c.get("/api/settings/shippers/A").json()["settings"][KEY] == C_NAME_EN

    bad = c.put("/api/settings/shippers/A", json={"settings": {KEY: "모델명"}})
    assert bad.status_code == 400 and bad.json()["error"]["code"] == "invalid_input"
    assert c.get("/api/settings/shippers/A").json()["settings"][KEY] == C_NAME_EN

    cleared = c.put("/api/settings/shippers/A", json={"settings": {KEY: None}})
    assert cleared.status_code == 200 and cleared.json()["settings"][KEY] is None
