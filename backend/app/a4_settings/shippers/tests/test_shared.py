"""화주 공유 표 맞추기(shared.py, HS 결정 12/10). Supabase는 가짜(public_db 함수 바꿔치기).
임시 규칙 폴더·임시 DATA_DIR, 가상 TEST 부호만 쓴다."""

import shutil

import pytest

from app.a4_settings.engine.service import RULES_DIR, UNSET
from app.a4_settings.shippers import overrides, registry, service, shared
from app.core.errors import AppError
from app.core.storage import public_db


class FakeShared:
    """Supabase 공유 표 흉내: shippers + shipper_settings, 함수 2개."""

    def __init__(self) -> None:
        self.rows = {
            "A": {
                "alias": "A",
                "name": "A사(가전)",
                "status": "active",
                "rev": 1,
                "values": {},
                "unset": [],
                "exc": [],
            },
            "B": {
                "alias": "B",
                "name": "B사(주방용품)",
                "status": "active",
                "rev": 1,
                "values": {},
                "unset": [],
                "exc": [],
            },
        }
        self.codes: dict[str, str] = {}
        self.offline = False
        self.not_ready = False

    def _guard(self) -> None:
        if self.not_ready:
            raise AppError("shared_not_ready", "없음", 503)
        if self.offline:
            raise AppError("supabase_offline", "끊김", 503)

    def list(self, token, include_deleted=False):
        self._guard()
        out = []
        for sid, r in sorted(self.rows.items()):
            if r["status"] != "active" and not include_deleted:
                continue
            out.append(
                {
                    "shipper_id": sid,
                    "alias": r["alias"],
                    "shipper_name": r["name"],
                    "status": r["status"],
                    "created_at": "2026-12-10T00:00:00+00:00",
                    "settings": {
                        "revision": r["rev"],
                        "values": r["values"],
                        "unset": r["unset"],
                        "exceptions": r["exc"],
                        "updated_at": "2026-12-10T01:00:00+00:00",
                    },
                }
            )
        return out

    def create(self, code, name, token, created_by="", unset=None):
        self._guard()
        h = public_db.code_hmac(code)
        if h in self.codes:
            sid = self.codes[h]
            return {"shipper_id": sid, "alias": self.rows[sid]["alias"], "existing": True}
        sid = f"S{len(self.rows) + 1:04d}"
        alias = chr(ord("A") + len(self.rows))
        self.rows[sid] = {
            "alias": alias,
            "name": name,
            "status": "active",
            "rev": 1,
            "values": {},
            "unset": list(unset or []),
            "exc": [],
        }
        self.codes[h] = sid
        return {"shipper_id": sid, "alias": alias, "existing": False}

    def save(self, sid, expected, values, unset, exceptions, token, updated_by=""):
        self._guard()
        r = self.rows[sid]
        if r["rev"] != expected:
            raise public_db.SharedConflict(r["rev"])
        r.update(rev=r["rev"] + 1, values=values, unset=unset, exc=exceptions)
        return r["rev"]


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("APP_ENV", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("SHIPPER_CODE_PEPPER", "test-pepper")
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
    fake = FakeShared()
    monkeypatch.setattr(public_db, "list_shared_shippers", fake.list)
    monkeypatch.setattr(public_db, "create_shipper", fake.create)
    monkeypatch.setattr(public_db, "save_shipper_settings", fake.save)
    monkeypatch.setattr(
        shared, "_state", {"last": 0.0, "wait_until": 0.0, "status": "never", "message": ""}
    )
    yield d, fake
    get_settings.cache_clear()


def test_create_uses_shared_id_and_alias(env):
    d, fake = env
    out = shared.create("TEST000000003", "테스트 화주", "tok", d)
    sid = out["settings"]["shipper_id"]
    assert sid == "S0003" and fake.rows[sid]["alias"] == "C"
    assert overrides.entry(sid)[shared.REV] == 1
    assert registry.load()["shippers"][sid]["alias"] == "C"
    assert fake.rows[sid]["unset"]  # 미설정 목록이 공유 표에도 간다
    assert "TEST000000003" not in str(fake.rows)  # 부호 원문은 안 보냄


def test_create_falls_back_to_local_before_migration(env):
    d, fake = env
    fake.not_ready = True
    out = shared.create("TEST000000003", "테스트 화주", "tok", d)
    assert out["settings"]["shipper_id"] == "S0003"
    assert shared.REV not in overrides.entry("S0003")


def test_create_offline_is_refused(env):
    d, fake = env
    fake.offline = True
    with pytest.raises(AppError) as e:
        shared.create("TEST000000003", "테스트 화주", "tok", d)
    assert e.value.code == "shared_offline"


def test_pull_adds_shipper_made_on_other_pc(env):
    d, fake = env
    fake.create("TEST000000004", "다른 PC 화주", "tok", unset=["x"])
    res = shared.pull("tok", force=True)
    assert res["status"] == "ok" and res["added"] == 1
    assert service.exists("S0003", d)
    assert service.shipper_name("S0003", d) == "다른 PC 화주"
    assert overrides.entry("S0003")[UNSET] == ["x"]


def test_pull_takes_newer_remote_settings(env):
    d, fake = env
    shared.pull("tok", force=True)
    fake.save("A", 1, {"max_rows_per_declaration": 7}, [], [{"key": "k"}], "tok")
    res = shared.pull("tok", force=True)
    assert res["updated"] == 1
    e = overrides.entry("A")
    assert e["values"] == {"max_rows_per_declaration": 7, "exceptions": [{"key": "k"}]}
    assert e[shared.REV] == 2
    # 끝난 기간(초기 기간)의 당시 규칙이 PC 장부에 남아 그 기간 행도 품목사항을 만들 수 있다(HS 12/10)
    from app.a4_settings.engine.service import rules_at

    old = rules_at("A", None)
    assert old.ok and old.status == "past"
    assert old.rules.max_rows_per_declaration != 7
    assert rules_at("A", e["rules_since"]).status == "current"


def test_push_after_save_and_conflict(env):
    d, fake = env
    shared.pull("tok", force=True)
    with registry.locked():
        store = overrides.load()
        store["shippers"]["A"]["values"] = {"max_rows_per_declaration": 3}
        overrides.save(store)
    assert shared.push_after_save("A", "tok")["status"] == "ok"
    assert (
        fake.rows["A"]["values"] == {"max_rows_per_declaration": 3} and fake.rows["A"]["rev"] == 2
    )
    # 다른 PC가 먼저 저장 → 저장 전 검사가 409로 막고 공유 값을 받아 온다
    fake.save("A", 2, {"max_rows_per_declaration": 9}, [], [], "tok")
    with pytest.raises(public_db.SharedConflict):
        shared.check_before_save("A", "tok")
    assert overrides.entry("A")["values"] == {"max_rows_per_declaration": 9}


def test_offline_save_is_kept_and_pushed_later(env):
    d, fake = env
    shared.pull("tok", force=True)
    with registry.locked():
        store = overrides.load()
        store["shippers"]["B"]["values"] = {"max_rows_per_declaration": 4}
        overrides.save(store)
    fake.offline = True
    assert shared.push_after_save("B", "tok")["status"] == "pending"
    assert overrides.entry("B")[shared.PENDING] is True
    fake.offline = False
    res = shared.pull("tok", force=True)
    assert res["pushed"] == 1 and fake.rows["B"]["values"] == {"max_rows_per_declaration": 4}
    assert shared.PENDING not in overrides.entry("B")


def test_pull_marks_deleted(env):
    d, fake = env
    shared.create("TEST000000003", "테스트 화주", "tok", d)
    fake.rows["S0003"]["status"] = "deleted"
    shared.pull("tok", force=True)
    assert not service.exists("S0003", d)


def test_pull_without_token_or_too_soon_is_skipped(env):
    assert shared.pull(None)["status"] == "skipped"
    assert shared.pull("tok", force=True)["status"] == "ok"
    assert shared.pull("tok")["status"] == "skipped"


def test_pull_offline_waits(env):
    d, fake = env
    fake.offline = True
    assert shared.pull("tok", force=True)["status"] == "offline"
    assert shared.status()["status"] == "offline"
