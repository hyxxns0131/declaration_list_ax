"""숨긴 실적(HS 결정 12/09): 다시 불러와도 저장 안 하고 목록에서 뺀다."""

from app.core.hidden_records import is_hidden
from app.core.schema.record import Record
from app.core.storage import work_db_more


def test_is_hidden():
    assert is_hidden("202200419648", "B")
    assert not is_hidden("202200419648", "A")
    assert is_hidden("202200419648")
    assert not is_hidden("", "B")


def test_hidden_record_not_saved_or_listed(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    work_db_more.save_record(Record(record_no="202200419648"), "B")
    work_db_more.save_product("p1", "B", "BOWL", {"model": "BOWL", "receipt_no": "202200419648"})
    assert work_db_more.list_records("B") == []
    assert work_db_more.get_record("202200419648") is None
    assert work_db_more.list_products("B") == []
    work_db_more.save_record(Record(record_no="202300000001"), "B")
    assert [r.record_no for r, _ in work_db_more.list_records("B")] == ["202300000001"]
    get_settings.cache_clear()
