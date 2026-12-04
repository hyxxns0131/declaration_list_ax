"""수입식품정보마루 해외제조업소 조회 읽기·등록일 채우기(가상 값, 네트워크 없음)."""

from datetime import date

import pytest

from app.a2_registry.factory_codes import mfds_bssh
from app.core.config import get_settings

HTML = """<table><tbody class="tb_left"><tr>
<td><strong class="td-title">번호</strong>1</td>
<td><strong class="td-title">업소코드</strong>TH000000001</td>
<td><strong class="td-title">업소명</strong>TEST FACTORY</td>
<td><strong class="td-title">국가</strong>태국</td>
<td><strong class="td-title">등록(승인)일</strong>2016-03-10</td>
<td><strong class="td-title">만료일</strong>2027-03-09</td>
</tr></tbody></table>"""


def test_parse_list():
    got = mfds_bssh.parse_list(HTML, "th000000001")
    assert got["registered_on"] == "2016-03-10" and got["expires_on"] == "2027-03-09"
    assert mfds_bssh.parse_list(HTML, "TH999") == {}


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    from app.core.storage import local_db

    local_db.migrate()
    yield
    get_settings.cache_clear()


def test_refresh_fills_only_empty(env):
    from app.a2_registry.factory_codes import service
    from app.core.storage import work_db_more as store

    for code, reg in (("TH000000001", None), ("TH000000002", "2024-01-01"), ("TH000000003", None)):
        store.save_factory({"code": code, "name": "", "address": "", "source": "담당자" if reg else "실적",
                            "registered_on": reg, "expires_on": None, "status": "확인 필요"})  # fmt: skip
    calls = []

    def fake(code):
        calls.append(code)
        return mfds_bssh.parse_list(HTML, code)

    out = service.refresh_from_mfds(fake, today=date(2026, 12, 4))
    assert out["filled"] == ["TH000000001"] and "TH000000003" in out["failed"]
    assert "TH000000002" not in calls  # 담당자 등록일은 덮지 않음
    row = store.get_factory("TH000000001")
    assert row["registered_on"] == "2016-03-10" and row["name"] == "TEST FACTORY"
    # 처음 등록일(2016) + 2년이 아니라 사이트 만료일(갱신 반영) 2027-03-09 → 유효
    f = next(x for x in service.list_factories(today=date(2026, 12, 4)) if x.code == "TH000000001")
    assert f.expires_on == "2027-03-09" and f.status == "유효"
