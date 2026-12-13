"""화면 화주 목록 제한(VISIBLE_SHIPPER_IDS, 배포 시연용 12/13)."""

from app.a4_settings.shippers import service
from app.core.config import get_settings


def _ids() -> list[str]:
    return [s["shipper_id"] for s in service.list_shippers()]


def test_visible_shippers_filter(monkeypatch):
    monkeypatch.setenv("VISIBLE_SHIPPER_IDS", "A")
    get_settings.cache_clear()
    try:
        assert _ids() == ["A"]
    finally:
        monkeypatch.delenv("VISIBLE_SHIPPER_IDS")
        get_settings.cache_clear()
    assert {"A", "B"} <= set(_ids())


def test_vercel_default_is_a_b(monkeypatch):
    monkeypatch.setattr("app.core.config.ON_VERCEL", True)
    monkeypatch.delenv("VISIBLE_SHIPPER_IDS", raising=False)
    assert get_settings().model_copy().visible_shippers == {"A", "B"}
