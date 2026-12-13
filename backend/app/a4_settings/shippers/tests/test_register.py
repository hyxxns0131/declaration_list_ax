"""신규 화주 등록(통관고유부호 + 화주명, 2차 기업 미팅 12/08): 검증·중복·id 생성·동시성·복구·환경·노출.
임시 규칙 폴더와 임시 DATA_DIR만 쓴다. 가상 TEST 부호만 쓴다(실제 부호·기업명 금지)."""

import functools
import hashlib
import json
import shutil
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from pydantic import ValidationError

from app.a4_settings.engine.service import (
    RULES_DIR,
    SettingsIncomplete,
    get_rules,
    never_unset_keys,
)
from app.a4_settings.router import NewShipper
from app.a4_settings.shippers import overrides, registry, service
from app.core.errors import AppError


def _hash(name: str) -> str:
    return hashlib.sha256((RULES_DIR / "shippers" / name).read_bytes()).hexdigest()


REAL_AB = {n: _hash(n) for n in ("A.json", "B.json")}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    d = tmp_path / "rules"
    (d / "shippers").mkdir(parents=True)
    for name in ("catalog.json", "default.json", "customs_code.json"):
        shutil.copy(RULES_DIR / name, d / name)
    for name in ("A.json", "B.json"):
        shutil.copy(RULES_DIR / "shippers" / name, d / "shippers" / name)
    yield d
    get_settings.cache_clear()


def _set_env(monkeypatch, value):
    from app.core.config import get_settings

    monkeypatch.setenv("APP_ENV", value)
    get_settings.cache_clear()


def _err(fn, *args) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*args)
    return e.value


def test_register_ok(env):
    out = service.create_shipper("TEST000000003", "주식회사 한국무역", env)
    sid = out["settings"]["shipper_id"]
    # 내부 id·가명은 자동(S0003·C사), 화면 이름은 입력한 화주명
    assert sid == "S0003" and out["settings"]["display_name"] == "C사"
    assert out["shipper_name"] == "주식회사 한국무역"
    # 저장소 rules 폴더에 만들지 않음(팀 협의 11/30)
    assert not (env / "shippers" / f"{sid}.json").exists()
    body = overrides.entry(sid)
    assert body["created"] is True and body["display_name"] == "C사" and body["values"] == {}
    assert "customs_code" not in body  # 부호 없음, 나머지는 default
    entry = registry.load()["shippers"][sid]
    assert entry["status"] == registry.ACTIVE and entry["customs_code"] == "TEST000000003"
    assert entry["alias"] == "C" and entry["shipper_name"] == "주식회사 한국무역"
    assert [s["display_name"] for s in service.list_shippers(env)][-1] == "주식회사 한국무역"
    assert "주식회사 한국무역" not in overrides.path().read_text(encoding="utf-8")  # 화주명은 등록부에만


def test_new_shipper_starts_unset(env):
    """12/08: 공통 기본 규칙을 자동 적용하지 않는다. 모든 업무 규칙이 미설정, 처리용 get_rules는 막힘.
    12/10: never_unset 규칙(세트 행 나누기)만 기본값(false) 확정 상태로 시작."""
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    fixed = never_unset_keys(env)
    rule_keys = set(service.rule_index(service.catalog(env))) - fixed
    out = service.get_shipper(sid, env)
    assert set(out["unset_keys"]) == rule_keys
    assert all(out["settings"][k] is None for k in rule_keys)
    assert all(out["settings"][k] is False for k in fixed)
    assert out["differs_from_default"] == []
    assert overrides.entry(sid)["values"] == {}  # 기본값을 값으로 복사해 두지 않음
    with pytest.raises(SettingsIncomplete) as e:
        get_rules(sid, env)
    assert e.value.status == 409 and "화주설정에서 먼저 정해 주세요" in e.value.message


@pytest.mark.parametrize(
    "code,name",
    [
        ("", "C"),
        ("TEST000000003", ""),
        ("TEST000000003", "   "),
        ("TEST00000003", "C"),
        ("TEST0000000031", "C"),
        ("ABCD000000003", "C"),
        ("TEST000000003", "가" * 101),
        ("TEST000000003", "한국<무역>"),
        ("TEST000000003", "한국\x07무역"),
    ],
)
def test_bad_input_400(env, code, name):
    e = _err(service.create_shipper, code, name, env)
    assert e.status == 400
    assert not list((env / "shippers").glob("S*.json"))
    assert overrides.load()["shippers"] == {}


def test_duplicate_code_409(env):
    assert _err(service.create_shipper, "TEST000000001", "C", env).status == 409  # A사 가상 부호
    service.create_shipper("TEST000000003", "C", env)
    e = _err(service.create_shipper, "TEST000000003", "D", env)
    assert e.status == 409 and e.message == "현재 사용 중인 화주의 통관고유부호입니다."


@pytest.mark.parametrize(
    "name", ["A사(가전)", "B사(주방용품)", "주식회사 한국무역", "주식회사  한국무역 ", "주식회사한국무역"]
)
def test_duplicate_name_409(env, name):
    service.create_shipper("TEST000000003", "주식회사 한국무역", env)
    e = _err(service.create_shipper, "TEST000000004", name, env)
    assert e.status == 409 and "이미 등록된 화주명" in e.message


@pytest.mark.parametrize(
    "name", ["주식회사 한국무역", "(주)한국무역", "㈜한국무역 2공장", "Korea Trading Co., Ltd.", "한국-무역 & 상사"]
)
def test_real_style_names_allowed(env, name):
    out = service.create_shipper("TEST000000003", name, env)
    assert out["shipper_name"] == name
    assert out["settings"]["display_name"] == "C사"  # 규칙·버전·드라이브용 가명은 그대로 자동


def test_normalize_and_auto_alias(env):
    out = service.create_shipper("  test000000004 ", "  주식회사   한국무역  ", env)
    sid = out["settings"]["shipper_id"]
    assert registry.load()["shippers"][sid]["customs_code"] == "TEST000000004"
    assert out["shipper_name"] == "주식회사 한국무역"  # 앞뒤·연속 공백 정리
    assert out["settings"]["display_name"] == "C사"
    assert service.create_shipper("TEST000000005", "둘째 상사", env)["settings"]["display_name"] == "D사"
    assert service.create_shipper("TEST000000006", "셋째 상사", env)["settings"]["display_name"] == "E사"


def test_ids_auto_and_not_reused(env, tmp_path):
    s3 = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    s4 = service.create_shipper("TEST000000004", "D", env)["settings"]["shipper_id"]
    assert (s3, s4) == ("S0003", "S0004")
    service.delete_shipper(s3, env)
    assert service.create_shipper("TEST000000005", "E", env)["settings"]["shipper_id"] == "S0005"
    # 등록부가 사라져도 DATA_DIR 설정·삭제 백업 이름으로 순번을 이어 간다
    registry.registry_path().unlink()
    assert service.create_shipper("TEST000000006", "F", env)["settings"]["shipper_id"] == "S0006"
    assert not any("TEST" in p.name for p in (env / "shippers").iterdir())


def _give_history(sid: str) -> None:
    """삭제 전 화주에 설정·실적·확정값·드라이브 연결을 만들어 둔다(재등록 화주로 넘어가지 않는지 보려고)."""
    from app.a4_settings.drive_folders import store as drive_store
    from app.core.schema.fields import Field
    from app.core.schema.history import C_MATERIAL, HistoryRow
    from app.core.schema.record import Record
    from app.core.storage import work_db, work_db_more

    service.save_shipper(sid, {"split_row_by_spec_class": True})
    work_db_more.save_record(Record(record_no="202300009990", products=["TEST-OLD-1"]), sid)
    row = HistoryRow(row_id="old-row-1", shipper_id=sid)
    row.cells[C_MATERIAL] = Field(final_value="폴리프로필렌")  # 담당자 확정값
    work_db.save_rows([row])
    data = drive_store.load()
    data["folders"][sid] = {
        "folder_id": "FAKE-OLD-FOLDER",
        "label": "C사",
        "saved_at": "2026-12-01T00:00:00",
    }
    drive_store.save(data)


def test_deleted_code_reregisters_as_new_shipper(env):
    """12/10: 삭제된 화주의 부호는 관리자 확인 없이 새 화주로 등록. 새 id·새 가명, 예전 자료는 잇지 않고 그대로 보존."""
    from app.a4_settings.drive_folders import service as drive_service
    from app.a4_settings.engine.service import UNSET
    from app.core.schema.history import C_MATERIAL
    from app.core.storage import work_db, work_db_more

    old = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    _give_history(old)
    service.delete_shipper(old, env)
    old_override = overrides.load()["shippers"][old]
    backups = sorted((env.parent / "data" / "deleted_shippers").glob("*.json"))

    # 화면 미리 검사와 실제 등록이 같은 기준: 둘 다 통과
    check = service.check_new_shipper("TEST000000003", "C", env)
    assert check["code"] == {"ok": True, "reason": None, "message": ""}
    out = service.create_shipper("TEST000000003", "C", env)
    new = out["settings"]["shipper_id"]

    # 새 화주 id·새 내부 가명(삭제된 쪽 id·가명은 다시 쓰지 않음)
    assert new != old and new == "S0004"
    assert out["settings"]["display_name"] == "D사" and out["shipper_name"] == "C"
    reg = registry.load()["shippers"]
    assert reg[new]["status"] == registry.ACTIVE and reg[new]["customs_code"] == "TEST000000003"
    # 기존 신규 등록 정책 그대로: 모두 미설정, 세트 행 나누기만 false 확정. 삭제 전 값(true)을 가져오지 않음
    fixed = never_unset_keys(env)
    entry = overrides.entry(new)
    assert entry["values"] == {}
    assert set(entry[UNSET]) == set(service.rule_index(service.catalog(env))) - fixed
    assert service.get_shipper(new, env)["settings"]["split_row_by_spec_class"] is False
    # 실적·확정값·드라이브 연결을 잇지 않음
    assert work_db_more.list_records(new) == []
    assert work_db.list_rows(new) == []
    assert drive_service.folder_id_for(new, env) is None
    # 12/11: 폴더는 입력한 화주명(C)으로 찾지만 연결은 저장돼 있지 않다(자료가 든 폴더면 확인 뒤에만 연결)
    assert drive_service.folder_labels(new, env) == ["C"]
    # 버전 기록은 가명 기준: 새 화주는 D사, 삭제된 화주 기록(C사)과 섞이지 않음
    assert reg[new]["alias"] == "D" and reg[old]["alias"] == "C"

    # 삭제된 화주의 과거 데이터는 그대로
    assert reg[old]["status"] == registry.DELETED and reg[old]["customs_code"] == "TEST000000003"
    assert overrides.load()["shippers"][old] == old_override
    assert old_override["values"].get("split_row_by_spec_class") is True
    assert sorted((env.parent / "data" / "deleted_shippers").glob("*.json")) == backups
    assert [r.record_no for r, s in work_db_more.list_records(old)] == ["202300009990"]
    rows = work_db.list_rows(old)
    assert [r.row_id for r in rows] == ["old-row-1"]
    assert rows[0].cells[C_MATERIAL].final_value == "폴리프로필렌"
    assert service.exists(old, env) is False  # 삭제된 화주가 되살아나지 않음
    assert [s["shipper_id"] for s in service.list_shippers(env)] == ["A", "B", new]


def test_reregistered_code_in_use_blocked_again(env):
    """재등록한 화주가 지금 쓰는 부호가 되면 다시 막힌다(미리 검사·등록 둘 다)."""
    old = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    service.delete_shipper(old, env)
    service.create_shipper("TEST000000003", "C", env)
    check = service.check_new_shipper("TEST000000003", "E", env)
    assert check["code"] == {
        "ok": False,
        "reason": "duplicate",
        "message": "현재 사용 중인 화주의 통관고유부호입니다.",
    }
    e = _err(service.create_shipper, "TEST000000003", "E", env)
    assert e.status == 409 and e.message == "현재 사용 중인 화주의 통관고유부호입니다."


def test_deleted_twice_then_reregister(env):
    """같은 부호로 등록·삭제를 두 번 해도 세 번째 등록이 된다(삭제 기록이 여러 개여도 막지 않음)."""
    for _ in range(2):
        sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
        service.delete_shipper(sid, env)
    third = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    reg = registry.load()["shippers"]
    same = [k for k, v in reg.items() if v["customs_code"] == "TEST000000003"]
    assert len(same) == 3 and [reg[k]["status"] for k in same].count(registry.ACTIVE) == 1
    assert reg[third]["status"] == registry.ACTIVE


def test_concurrent_same_code(env):
    aliases = ["C", "D", "E", "F", "G", "H", "I", "J"]

    def go(alias):
        try:
            service.create_shipper("TEST000000003", alias, env)
            return 200
        except AppError as e:
            return e.status

    with ThreadPoolExecutor(max_workers=8) as ex:
        results = list(ex.map(go, aliases))
    assert results.count(200) == 1 and results.count(409) == 7
    assert len(overrides.created_ids()) == 1
    assert not list((env / "shippers").glob("S*.json"))


def test_save_failure_rolls_back(env, monkeypatch):
    service.create_shipper("TEST000000003", "C", env)
    before = registry.load()
    real_save = registry.save
    calls = {"n": 0}

    def flaky(data):
        calls["n"] += 1
        if calls["n"] == 2:  # pending 저장 다음, active 저장에서 실패
            raise OSError("disk")
        real_save(data)

    monkeypatch.setattr(registry, "save", flaky)
    e = _err(service.create_shipper, "TEST000000004", "D", env)
    assert e.status == 500
    assert not (env / "shippers" / "S0004.json").exists()
    assert "S0004" not in overrides.load()["shippers"]  # DATA_DIR 설정도 되돌림
    assert registry.load() == before


def test_reconcile_after_crash(env):
    (env / "shippers" / "S0003.json").write_text(
        json.dumps({"shipper_id": "S0003", "display_name": "C사"}), encoding="utf-8"
    )
    registry.save(
        {
            "version": 1,
            "last_seq": 4,
            "shippers": {
                "S0003": {"alias": "C", "customs_code": "TEST000000003", "status": "pending"},
                "S0004": {"alias": "D", "customs_code": "TEST000000004", "status": "pending"},
            },
        }
    )
    assert _err(service.create_shipper, "TEST000000003", "X", env).status == 409  # 살아난 C사
    sid = service.create_shipper("TEST000000004", "D", env)["settings"]["shipper_id"]
    data = registry.load()["shippers"]
    assert data["S0003"]["status"] == registry.ACTIVE
    assert data["S0004"]["status"] == registry.ABANDONED
    assert sid == "S0005"  # 버려진 S0004도 재사용하지 않음


def test_lock_wait_and_timeout(env, monkeypatch):
    held, release = threading.Event(), threading.Event()

    def hold():
        with registry.locked():
            held.set()
            release.wait(5)

    t = threading.Thread(target=hold)
    t.start()
    held.wait(5)
    monkeypatch.setattr(registry, "locked", functools.partial(registry.locked, timeout=0.2))
    assert _err(service.create_shipper, "TEST000000003", "C", env).status == 503
    release.set()
    t.join()
    assert service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"] == "S0003"
    assert (
        registry.registry_path().parent / registry.LOCK_NAME
    ).exists()  # 잠금 파일은 지우지 않음


def test_env_dev_and_prod(env, monkeypatch):
    _set_env(monkeypatch, "demo")
    assert service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"] == "S0003"
    _set_env(monkeypatch, "prod")
    e = _err(service.create_shipper, "TEST000000004", "D", env)
    assert e.status == 400 and "가상(TEST)" in e.message
    e = _err(service.create_shipper, "ABCDE1234567890", "D", env)
    assert e.status == 400 and "확정되기 전" in e.message
    assert service.check_new_shipper("TEST000000004", "D", env)["mode"] == "prod"


def test_check_api(env):
    ok = service.check_new_shipper("TEST000000003", "C", env)
    assert ok == {
        "mode": "dev",
        "code": {"ok": True, "reason": None, "message": ""},
        "name": {"ok": True, "reason": None, "message": ""},
    }
    dup = service.check_new_shipper("test000000001", "a사(가전)", env)
    assert dup["code"]["reason"] == "duplicate" and dup["name"]["reason"] == "duplicate"
    assert service.check_new_shipper("TEST000000003", "", env)["name"]["reason"] == "required"
    assert not registry.registry_path().exists()  # 검사만으로는 저장하지 않음


def test_no_code_exposure(env, tmp_path):
    code = "TEST000000003"
    sid = service.create_shipper(code, "C", env)["settings"]["shipper_id"]
    texts = [
        json.dumps(service.list_shippers(env)),
        json.dumps(service.get_shipper(sid, env)),
        json.dumps(service.check_new_shipper(code, "D", env)),
        _err(service.create_shipper, code, "D", env).message,
        overrides.path().read_text(encoding="utf-8"),  # DATA_DIR 화주 설정 파일 전체
    ]
    with sqlite3.connect(tmp_path / "t.db") as conn:
        texts += [
            " ".join(map(str, r))
            for r in conn.execute("select action, target, detail from audit_log")
        ]
    assert not any(code in t for t in texts)


def test_router_rejects_old_body():
    with pytest.raises(ValidationError):
        NewShipper.model_validate({"shipper_id": "C", "display_name": "C사"})
    with pytest.raises(ValidationError):
        NewShipper.model_validate({"customs_code": "TEST000000003", "alias": "C"})  # 별칭은 이제 서버가 정함
    assert NewShipper.model_validate({"customs_code": "X", "shipper_name": "주식회사 한국무역"})


def test_real_ab_unchanged():
    assert {n: _hash(n) for n in REAL_AB} == REAL_AB
