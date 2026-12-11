"""화주 삭제를 공유 표에 올리기(PM 요청 12/11)."""

from app.a4_settings.shippers import shared
from app.core.errors import AppError


def test_push_delete_ok(monkeypatch):
    called = []
    monkeypatch.setattr(
        shared.public_db,
        "delete_shared_shipper",
        lambda sid, tok, deleted_by="": called.append(sid),
    )
    monkeypatch.setattr(shared.local_db, "audit", lambda *a, **k: None)
    assert shared.push_delete("S0003", "tok") == {"status": "ok"}
    assert called == ["S0003"]


def test_push_delete_offline_is_pending(monkeypatch):
    def boom(*a, **k):
        raise AppError("supabase_offline", "x", 503)

    monkeypatch.setattr(shared.public_db, "delete_shared_shipper", boom)
    assert shared.push_delete("S0003", "tok")["status"] == "pending"
