"""화주 설정 저장 방식(팀 협의 11/30): 저장소 rules/*.json은 기본값으로 읽기만, 화면 저장 값·신규 화주는 DATA_DIR.

- 임시 rules 폴더(실제 A·B 파일 복사본)와 임시 DATA_DIR·DB만 쓴다. 가상 TEST 부호·가상 별칭만 쓴다.
- 실제 저장소 backend/rules/ 폴더는 모든 테스트 앞뒤로 파일 해시가 같아야 한다.
- 드라이브·외부 API는 부르지 않는다(이 기능은 쓰지 않고, conftest가 토큰 경로도 막는다).
"""

import hashlib
import json
import shutil
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

from app.a4_settings.engine.service import RULES_DIR, SettingsIncomplete, get_rules
from app.a4_settings.shippers import overrides, registry, service
from app.a4_settings.shippers.tests.new_shipper import configure
from app.core.errors import AppError

A_FILE = json.loads((RULES_DIR / "shippers" / "A.json").read_text(encoding="utf-8"))
B_FILE = json.loads((RULES_DIR / "shippers" / "B.json").read_text(encoding="utf-8"))


def _hashes(root: Path) -> dict[str, str]:
    """폴더 안 모든 파일의 sha256(상대 경로 → 해시). 파일이 생기거나 지워지거나 바뀌면 달라진다."""
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture(autouse=True)
def _real_rules_guard():
    """실제 저장소 rules 폴더는 어떤 테스트에서도 바뀌면 안 된다."""
    before = _hashes(RULES_DIR)
    yield
    assert _hashes(RULES_DIR) == before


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


def _err(fn, *args) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*args)
    return e.value


def _ids(env) -> list[str]:
    return [s["shipper_id"] for s in service.list_shippers(env)]


def _restart():
    """재실행 흉내: 설정 캐시를 비워 파일에서 다시 읽게 한다."""
    from app.core.config import get_settings

    get_settings.cache_clear()


# 1
def test_repo_rules_untouched_by_save_create_delete(env):
    before = _hashes(env)
    a = service.get_shipper("A", env)["settings"]
    a["color_check"] = True  # A.json은 false → 기준과 다름
    service.save_shipper("A", a, env)
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    got = service.get_shipper(sid, env)
    s = got["settings"]
    s["max_rows_per_declaration"] = 3
    rest = [k for k in got["unset_keys"] if k != "max_rows_per_declaration"]  # 나머지는 미설정 그대로
    service.save_shipper(sid, s, env, unset=rest)
    service.delete_shipper(sid, env)
    assert _hashes(env) == before


# 2
def test_save_unchanged_keeps_required_docs_no_mask_names(env):
    out = service.save_shipper("A", service.get_shipper("A", env)["settings"], env)
    assert overrides.entry("A")["values"] == {}  # 바꾼 것이 없으면 저장 값도 없다
    s = out["settings"]
    assert s["required_docs"] == A_FILE["required_docs"]
    assert s["exceptions"] == A_FILE["exceptions"]
    assert s["merge_spare_parts"] is True and s["display_name"] == A_FILE["display_name"]

    out = service.save_shipper("B", service.get_shipper("B", env)["settings"], env)
    assert overrides.entry("B")["values"] == {}
    assert out["settings"]["required_docs"] == B_FILE["required_docs"]
    assert out["settings"]["max_rows_per_declaration"] == B_FILE["max_rows_per_declaration"]
    assert "mask_names" not in overrides.path().read_text(encoding="utf-8")


# 3
def test_saved_values_persist_after_restart(env):
    s = service.get_shipper("B", env)["settings"]
    s["max_rows_per_declaration"] = 7
    service.save_shipper("B", s, env)
    _restart()
    got = service.get_shipper("B", env)
    assert got["settings"]["max_rows_per_declaration"] == 7
    assert "max_rows_per_declaration" in got["differs_from_default"]
    assert get_rules("B", env).max_rows_per_declaration == 7
    assert got["settings"]["required_docs"] == B_FILE["required_docs"]  # 다른 값은 그대로


# 4
def test_partial_save_keeps_previous_and_revert_removes(env):
    service.save_shipper("A", {"color_check": True}, env)
    service.save_shipper("A", {"same_record_same_spec": False}, env)
    assert overrides.entry("A")["values"] == {"color_check": True, "same_record_same_spec": False}
    service.save_shipper("A", {"color_check": A_FILE["color_check"]}, env)  # 기준 값으로 되돌림
    assert overrides.entry("A")["values"] == {"same_record_same_spec": False}
    r = get_rules("A", env)
    assert r.color_check is A_FILE["color_check"] and r.same_record_same_spec is False


# 5
def test_get_rules_reflects_saved_values(env):
    service.save_shipper("A", {"group_by_color": True}, env)
    assert get_rules("A", env).group_by_color is True
    store = overrides.load()  # 저장 파일을 손으로 고친 경우
    store["shippers"]["A"]["values"].update(
        {"group_by_maker": False, "mask_names": ["X"], "shipper_id": "Z", "display_name": "가짜"}
    )
    overrides.save(store)
    r = get_rules("A", env)
    assert r.group_by_maker is False  # 12/07부터 끌 수 있다(저장 값 그대로)
    assert r.shipper_id == "A" and r.display_name == A_FILE["display_name"]
    assert getattr(r, "mask_names", None) == []
    with pytest.raises(AppError):
        service.save_shipper("A", {"group_by_maker": False, "color_check": "x"}, env)  # 검증 유지


# 6
def test_new_shipper_in_data_dir_only(env):
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    assert not (env / "shippers" / f"{sid}.json").exists()
    assert {"shipper_id": sid, "display_name": "C"} in service.list_shippers(env)  # 화면 = 입력한 화주명
    # 12/08: 새 화주는 모든 업무 규칙이 미설정 — 처리용 get_rules는 기본값으로 채우지 않고 막는다
    with pytest.raises(SettingsIncomplete):
        get_rules(sid, env)
    got = service.get_shipper(sid, env)
    assert got["settings"]["required_docs"] is None and got["settings"]["color_check"] is None
    service.save_shipper(sid, {"color_check": False}, env)
    assert service.get_shipper(sid, env)["settings"]["color_check"] is False
    assert "color_check" not in service.get_shipper(sid, env)["unset_keys"]
    configure(sid, env)
    assert get_rules(sid, env).color_check is False and get_rules(sid, env).display_name == "C사"


# 7
def test_deleted_never_reappears_and_id_not_reused(env, tmp_path):
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    service.save_shipper(sid, {"color_check": False}, env)
    out = service.delete_shipper(sid, env)
    _restart()
    assert sid not in _ids(env)
    assert _err(service.get_shipper, sid, env).status == 404
    assert _err(service.save_shipper, sid, {"color_check": True}, env).status == 404
    backup = json.loads(
        (tmp_path / "data" / "deleted_shippers" / out["backup"]).read_text(encoding="utf-8")
    )
    assert backup["settings"]["values"] == {"color_check": False}
    nxt = service.create_shipper("TEST000000004", "D", env)["settings"]["shipper_id"]
    assert nxt != sid and sid not in _ids(env)


# 8
def test_default_shippers_delete_refused_settings_kept(env):
    service.save_shipper("A", {"color_check": True}, env)
    for sid in ("A", "B"):
        assert _err(service.delete_shipper, sid, env).status == 409
    assert overrides.entry("A")["values"] == {"color_check": True}
    assert overrides.deleted_ids() == set()
    assert _ids(env) == ["A", "B"]


# 9
def test_create_failure_rolls_back_both(env, monkeypatch):
    reg_before = registry.load()
    real_reg_save = registry.save
    calls = {"n": 0}

    def flaky_reg(data):
        calls["n"] += 1
        if calls["n"] == 2:  # pending 저장 다음, active 저장에서 실패
            raise OSError("disk")
        real_reg_save(data)

    monkeypatch.setattr(registry, "save", flaky_reg)
    e = _err(service.create_shipper, "TEST000000003", "C", env)
    assert e.status == 500
    assert overrides.load()["shippers"] == {}
    assert registry.load() == reg_before
    assert _ids(env) == ["A", "B"]

    # DATA_DIR 되돌리기까지 실패해도 등록부가 active가 아니므로 목록에 나오지 않고, id도 다시 쓰지 않는다
    calls["n"] = 0
    real_ov_save = overrides.save
    ov_calls = {"n": 0}

    def flaky_ov(data):
        ov_calls["n"] += 1
        if ov_calls["n"] == 2:  # created 저장 다음, 되돌리기 저장에서 실패
            raise OSError("disk")
        real_ov_save(data)

    monkeypatch.setattr(overrides, "save", flaky_ov)
    e = _err(service.create_shipper, "TEST000000003", "C", env)
    assert e.status == 500
    left = [k for k, v in overrides.load()["shippers"].items() if v.get("created")]
    assert len(left) == 1
    assert _ids(env) == ["A", "B"] and service.exists(left[0], env) is False
    monkeypatch.setattr(registry, "save", real_reg_save)
    monkeypatch.setattr(overrides, "save", real_ov_save)
    nxt = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    assert nxt != left[0]


# 10
def _backups(tmp_path, sid) -> list[Path]:
    d = tmp_path / "data" / "deleted_shippers"
    return sorted(d.glob(f"{sid}-*.json")) if d.exists() else []


def _broken(*_a, **_kw):
    raise OSError("disk")


def test_delete_failure_rolls_back_mark(env, monkeypatch, tmp_path):
    """등록부 저장 실패 → 삭제 표시를 되돌리고, 되돌리기가 성공했으니 이번 백업 복사본도 지운다."""
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    real_reg_save = registry.save
    monkeypatch.setattr(registry, "save", _broken)
    e = _err(service.delete_shipper, sid, env)
    assert (e.status, e.code) == (500, "save_failed")
    assert "이전 상태로 되돌렸습니다" in e.message
    assert not overrides.entry(sid).get("deleted")
    assert registry.load()["shippers"][sid]["status"] == registry.ACTIVE
    assert sid in _ids(env) and service.exists(sid, env) is True
    assert _backups(tmp_path, sid) == []  # 취소된 삭제의 백업은 남지 않음
    monkeypatch.setattr(registry, "save", real_reg_save)
    service.delete_shipper(sid, env)  # 바로 다시 삭제해도(같은 초) 백업 이름이 겹치지 않음
    assert sid not in _ids(env) and len(_backups(tmp_path, sid)) == 1


def test_delete_failure_rollback_failed_keeps_backup(env, monkeypatch, tmp_path):
    """삭제 표시 되돌리기까지 실패하면 백업 복사본은 반드시 남긴다(되살릴 근거)."""
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    service.save_shipper(sid, {"color_check": False}, env)
    real_ov_save = overrides.save
    ov_calls = {"n": 0}

    def flaky_ov(data):
        ov_calls["n"] += 1
        if ov_calls["n"] == 2:  # 삭제 표시 저장 다음, 되돌리기 저장에서 실패
            raise OSError("disk")
        real_ov_save(data)

    monkeypatch.setattr(registry, "save", _broken)
    monkeypatch.setattr(overrides, "save", flaky_ov)
    e = _err(service.delete_shipper, sid, env)
    assert (e.status, e.code) == (500, "save_failed")
    kept = _backups(tmp_path, sid)
    assert len(kept) == 1
    body = json.loads(kept[0].read_text(encoding="utf-8"))
    assert body["settings"]["created"] is True
    assert body["settings"]["values"] == {"color_check": False}


def test_delete_failure_backup_cleanup_error_keeps_error_handling(env, monkeypatch, tmp_path):
    """되돌리기는 성공했지만 백업 지우기가 실패해도 같은 500 save_failed, 삭제 표시는 되돌려져 있다."""
    sid = service.create_shipper("TEST000000003", "C", env)["settings"]["shipper_id"]
    # 이 블록 안에서만 바꾼다(fixture의 DATA_DIR 등 다른 설정은 건드리지 않음)
    with monkeypatch.context() as m:
        m.setattr(registry, "save", _broken)
        m.setattr(Path, "unlink", _broken)
        e = _err(service.delete_shipper, sid, env)
    assert (e.status, e.code) == (500, "save_failed")
    assert not overrides.entry(sid).get("deleted")
    assert sid in _ids(env)
    assert len(_backups(tmp_path, sid)) == 1  # 지우기 실패로 남은 복사본(해 없음)


# 11
def test_reconcile_with_data_dir_entry(env):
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
    overrides.save(
        {
            "version": 1,
            "shippers": {"S0003": {"created": True, "display_name": "C사", "values": {}}},
        }
    )
    assert service.exists("S0003", env) is False  # pending인 동안은 보이지 않음
    sid = service.create_shipper("TEST000000005", "E", env)["settings"]["shipper_id"]
    data = registry.load()["shippers"]
    assert data["S0003"]["status"] == registry.ACTIVE
    assert data["S0004"]["status"] == registry.ABANDONED
    assert sid == "S0005"
    assert {"shipper_id": "S0003", "display_name": "C사"} in service.list_shippers(env)
    assert "S0004" not in _ids(env)


# 12
def test_legacy_repo_file_compat(env, tmp_path):
    legacy = env / "shippers" / "S0009.json"  # 예전 방식으로 저장소에 만든 화주(등록부 없음)
    legacy.write_text(json.dumps({"shipper_id": "S0009", "display_name": "Q사"}), encoding="utf-8")
    before = _hashes(env)
    assert {"shipper_id": "S0009", "display_name": "Q사"} in service.list_shippers(env)
    service.save_shipper("S0009", {"color_check": False}, env)
    assert overrides.entry("S0009")["values"] == {"color_check": False}
    assert get_rules("S0009", env).color_check is False
    out = service.delete_shipper("S0009", env)
    assert _hashes(env) == before and legacy.exists()  # 파일은 지우거나 옮기지 않는다
    assert "S0009" not in _ids(env) and service.exists("S0009", env) is False
    backup = json.loads(
        (tmp_path / "data" / "deleted_shippers" / out["backup"]).read_text(encoding="utf-8")
    )
    assert backup["repo_file"] == {"shipper_id": "S0009", "display_name": "Q사"}


# 13
def test_concurrent_saves_keep_both_keys(env):
    base = service.get_shipper("B", env)["settings"]
    keys = [
        "merge_spare_parts",
        "product_name_with_model",
        "spare_same_as_model",
        "split_record_by_part",
        "same_record_same_spec",
        "group_by_color",
        "one_record_per_declaration",
    ]

    def go(key):
        service.save_shipper("B", {key: not base[key]}, env)
        return key

    with ThreadPoolExecutor(max_workers=len(keys)) as ex:
        list(ex.map(go, keys))
    values = overrides.entry("B")["values"]
    assert {k: values.get(k) for k in keys} == {k: not base[k] for k in keys}
    r = get_rules("B", env)
    assert all(getattr(r, k) is (not base[k]) for k in keys)
