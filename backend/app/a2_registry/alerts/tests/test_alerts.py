"""만료 알림 단계(3개월·1개월 전, 미팅 11/24)."""

from app.a2_registry.alerts.service import stage_for
from app.core.fx import convert_to_usd


def test_stage():
    assert stage_for(25, [90, 30]) == 30
    assert stage_for(60, [90, 30]) == 90
    assert stage_for(120, [90, 30]) is None
    assert stage_for(-1, [90, 30]) is None


def test_usd_conversion_via_krw():
    rates = {"USD": {"rate": 1400.0, "unit": 1}, "CNY": {"rate": 200.0, "unit": 1}}
    assert convert_to_usd(700, "CNY", rates) == (100.0, "")
    assert convert_to_usd(5, "USD", {}) == (5, "")
    assert convert_to_usd(5, "EUR", rates)[0] is None


def test_expired_shown_but_not_mailed(tmp_path, monkeypatch):
    """12/04: 이미 만료된 것은 화면(expired)에만, 메일 대상(expiring)에는 없음."""
    from datetime import date

    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ALERT_DAYS_BEFORE", "90,30")
    from app.core.config import get_settings

    get_settings.cache_clear()
    from app.a2_registry.alerts import service
    from app.a2_registry.factory_codes.service import MFDS_SOURCE
    from app.core.storage import local_db
    from app.core.storage import work_db_more as store

    local_db.migrate()
    base = {
        "name": "가상",
        "address": "",
        "registered_on": None,
        "status": "",
        "source": MFDS_SOURCE,
    }
    store.save_factory({**base, "code": "ZZ000000001", "expires_on": "2026-11-01"})
    store.save_factory({**base, "code": "ZZ000000002", "expires_on": "2026-12-20"})
    today = date(2026, 12, 4)
    assert [a.record_no for a in service.expired(None, today=today)] == ["ZZ000000001"]
    assert [
        a.record_no for a in service.expiring(None, today=today) if a.kind == "factory_code"
    ] == ["ZZ000000002"]
    get_settings.cache_clear()
