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
    assert e.status == 409 and e.message == "이미 등록된 통관고유부호입니다."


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


def test_deleted_code_blocked_name_reusable_alias_not(env):
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    service.delete_shipper(sid, env)
    assert registry.load()["shippers"][sid]["status"] == registry.DELETED
    e = _err(service.create_shipper, "TEST000000003", "C", env)
    assert e.status == 409 and "삭제된 화주" in e.message
    out = service.create_shipper("TEST000000007", "C", env)  # 화주명은 다시 쓸 수 있음
    assert out["shipper_name"] == "C"
    assert out["settings"]["display_name"] == "D사"  # 삭제된 화주의 가명(C)은 다시 쓰지 않음(버전·폴더 섞임 방지)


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
