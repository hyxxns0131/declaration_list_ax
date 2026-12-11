"""삭제한 화주의 부호 다시 등록 — 공유 표(Supabase)와 미리 검사·등록 기준 맞추기(12/11 실제 오류 재현).

재현: 이 PC에서 공유 표로 화주를 만들고(같은 부호) → 이 PC에서 삭제(공유 표에는 삭제가 반영되지 않음) → 받기(pull)가
등록부 상태를 공유 표 값 active로 되돌림 → 미리 검사는 '사용 가능'이었는데 등록하면 공유 표가 같은 부호 화주를 돌려줘
'이미 등록된 화주입니다(다른 PC에서 추가)'가 나왔다. 실제로는 이 PC가 만들고 이 PC가 지운 화주다.
이제: 미리 검사·등록이 같은 기준(deleted_shared)으로 막고 실제 이유를 보인다. '다른 PC에서 추가'는 이 PC 등록부에 없는
부호일 때만. 공유 표에서 삭제가 반영되면(받기가 등록부를 deleted로) 다시 등록할 수 있다. 가짜 공유 표·가상 TEST 부호만."""

import pytest
from fastapi.testclient import TestClient

from app.a4_settings import router as settings_router
from app.a4_settings.shippers import registry, service, shared
from app.a4_settings.shippers.tests.test_shared import env  # noqa: F401 — 가짜 공유 표 픽스처
from app.core.errors import AppError

CODE = "TEST555555555"


def _made_here_then_deleted(d, fake):
    old = shared.create(CODE, "예전 화주", "tok", d)["settings"]["shipper_id"]
    service.delete_shipper(old, d)
    assert fake.rows[old]["status"] == "active"  # 공유 표에는 삭제가 가지 않는다(지금 구조)
    shared.pull(
        "tok", force=True
    )  # 등록부 상태가 공유 표 기준 active로 돌아온다(실제 데이터와 같은 상태)
    assert registry.load()["shippers"][old]["status"] == registry.ACTIVE
    assert not service.exists(old, d)  # 목록에는 없음
    return old


def test_check_and_create_use_same_reason(env):  # noqa: F811
    d, fake = env
    old = _made_here_then_deleted(d, fake)
    out = service.check_new_shipper(CODE, "djdnas", d)
    assert out["code"]["ok"] is False and out["code"]["reason"] == service.DELETED_SHARED
    assert out["name"]["ok"] is True
    assert CODE not in str(out)
    with pytest.raises(AppError) as e:
        service.create_shipper(CODE, "djdnas", d)
    assert (e.value.code, e.value.status) == ("deleted_not_synced", 409)
    before = set(registry.load()["shippers"])
    with pytest.raises(AppError) as e:
        shared.create(
            CODE, "djdnas", "tok", d
        )  # 공유 표는 예전 화주를 돌려준다 → 사본에 새로 만들지 않음
    assert set(registry.load()["shippers"]) == before and not service.exists(old, d)


def test_local_only_delete_still_reregisters(env):  # noqa: F811
    """공유 표를 쓰지 않는(받기 없음) 경우는 12/10 규칙대로 같은 부호를 새 화주로 등록할 수 있다."""
    d, _fake = env
    old = service.create_shipper(CODE, "예전 화주", d)["settings"]["shipper_id"]
    service.delete_shipper(old, d)
    assert service.check_new_shipper(CODE, "djdnas", d)["code"]["ok"] is True
    new = service.create_shipper(CODE, "djdnas", d)["settings"]["shipper_id"]
    assert new != old and service.exists(new, d)


def test_shared_delete_reflected_unblocks(env):  # noqa: F811
    d, fake = env
    old = _made_here_then_deleted(d, fake)
    fake.rows[old]["status"] = "deleted"  # 공유 표에서 삭제가 반영되면
    shared.pull("tok", force=True)
    assert registry.load()["shippers"][old]["status"] == registry.DELETED
    assert service.check_new_shipper(CODE, "djdnas", d)["code"]["ok"] is True


def _client(monkeypatch, d, token="tok"):
    from app.core.config import get_settings
    from app.main import app

    monkeypatch.setenv("AUTH_ENABLED", "false")  # 로그인 대신 토큰을 직접 넣는다(_token 바꿔치기)
    get_settings.cache_clear()
    monkeypatch.setattr(service, "RULES_DIR", d)
    monkeypatch.setattr(settings_router, "_token", lambda request: token)
    # 드라이브 준비는 이 테스트 범위 밖(등록 결과만 본다)
    monkeypatch.setattr(
        settings_router.drive_folders, "prepare_drive", lambda sid: {"state": "not_applicable"}
    )
    return TestClient(app)


def test_api_reason_is_not_other_pc(env, monkeypatch):  # noqa: F811
    d, fake = env
    _made_here_then_deleted(d, fake)
    calls = []
    real = fake.create
    monkeypatch.setattr(
        shared.public_db, "create_shipper", lambda *a, **k: calls.append(1) or real(*a, **k)
    )
    c = _client(monkeypatch, d)
    chk = c.post(
        "/api/settings/shippers/check", json={"customs_code": CODE, "shipper_name": "djdnas"}
    )
    assert chk.json()["code"]["reason"] == "deleted_shared"
    r = c.post("/api/settings/shippers", json={"customs_code": CODE, "shipper_name": "djdnas"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "deleted_not_synced", r.text
    assert "다른 PC" not in r.text and CODE not in r.text
    assert calls == []  # 공유 표에 보내기 전에 막는다(중복 요청 없음)


def test_api_other_pc_message_only_with_evidence(env, monkeypatch):  # noqa: F811
    """이 PC 등록부에 없는 부호를 다른 PC가 공유 표에 만든 경우에만 '다른 PC에서 추가'."""
    d, fake = env
    fake.create("TEST000000777", "다른 PC 화주", "tok")
    c = _client(monkeypatch, d)
    # 받기 간격(15초) 안이라 미리 검사는 모른다 → 등록 때 공유 표가 알려 준다
    shared._state["last"] = 9e18
    r = c.post(
        "/api/settings/shippers", json={"customs_code": "TEST000000777", "shipper_name": "새 이름"}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "exists"
    assert "다른 PC" in r.json()["error"]["message"]


def test_api_new_code_registers(env, monkeypatch):  # noqa: F811
    d, fake = env
    _made_here_then_deleted(d, fake)
    c = _client(monkeypatch, d)
    r = c.post(
        "/api/settings/shippers", json={"customs_code": "TEST000000888", "shipper_name": "djdnas"}
    )
    assert r.status_code == 200, r.text
    sid = r.json()["settings"]["shipper_id"]
    assert service.exists(sid, d) and sid in {s["shipper_id"] for s in service.list_shippers(d)}
