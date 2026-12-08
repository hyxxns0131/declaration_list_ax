"""공통 화주 목록(/api/core/shippers)과 A4 화주 목록(/api/settings/shippers)이 같은지.

- 화면의 화주 선택·관리와 모든 탭의 화주 고르기는 /core/shippers(KHS)를 쓴다.
- 신규 화주는 DATA_DIR에만 등록되므로(팀 협의 11/30) /core/shippers가 A4 list_shippers()를 쓴다
  (core/router.py 변경, JUJ 제안·담당자 승인 12/01, KHS 검토 필요). 버그 재현: 등록 성공 후 공통 목록에 안 보이던 문제.
- 임시 DATA_DIR·DB(conftest)와 실제 저장소 rules(읽기만)를 쓴다. 가상 TEST 부호·별칭만. 외부 호출 없음.
"""

import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from app.a4_settings.engine.service import RULES_DIR

CODE = "TEST000000009"


def _hashes() -> dict[str, str]:
    return {
        str(p.relative_to(RULES_DIR)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(RULES_DIR.rglob("*"))
        if p.is_file()
    }


@pytest.fixture()
def client(monkeypatch):
    monkeypatch.setenv("AUTH_ENABLED", "false")  # 자동 테스트에서만 (RULES 7-4)
    monkeypatch.setenv("APP_ENV", "local")
    from app.core.config import get_settings

    get_settings.cache_clear()
    before = _hashes()
    from app.main import app

    yield TestClient(app)
    assert _hashes() == before  # 실제 저장소 rules 폴더는 바뀌지 않는다
    get_settings.cache_clear()


def _core(c) -> list[str]:
    return [s["shipper_id"] for s in c.get("/api/core/shippers").json()]


def _a4(c) -> list[str]:
    return [s["shipper_id"] for s in c.get("/api/settings/shippers").json()]


def _create(c, name: str = "주식회사 한국무역") -> str:
    r = c.post("/api/settings/shippers", json={"customs_code": CODE, "shipper_name": name})
    assert r.status_code == 200
    return r.json()["settings"]["shipper_id"]


def test_default_shippers_listed_in_both(client):
    assert {"A", "B"} <= set(_core(client))
    assert {"A", "B"} <= set(_a4(client))


def test_core_list_never_contains_customs_code(client):
    _create(client)
    assert CODE not in json.dumps(client.get("/api/core/shippers").json())


def test_new_shipper_appears_in_core_list(client):
    sid = _create(client)
    assert sid in _a4(client)
    assert sid in _core(client)  # 화주 선택·관리·모든 탭에 보여야 한다
    names = {s["shipper_id"]: s["display_name"] for s in client.get("/api/core/shippers").json()}
    assert names[sid] == "주식회사 한국무역"  # 화면에는 입력한 화주명(12/08)


def test_deleted_shipper_removed_from_core_list(client):
    sid = _create(client)
    assert sid in _core(client)  # 삭제 전에는 공통 목록에 있어야 한다(없으면 아래 확인이 의미 없음)
    assert client.delete(f"/api/settings/shippers/{sid}").status_code == 200
    assert sid not in _a4(client)
    assert sid not in _core(client)


def test_core_list_equals_a4_list(client):
    _create(client)
    assert client.get("/api/core/shippers").json() == client.get("/api/settings/shippers").json()
