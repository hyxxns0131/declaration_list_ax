"""해외제조업소 코드 갱신 (A2-5, RULES 11-8-1). 가상 코드만 쓴다."""

from datetime import date

import pytest

from app.a2_registry.factory_codes.service import expires_on, status_for

STAGES = [90, 30]


def test_expires_two_years_after_registration():
    assert expires_on(date(2025, 1, 10), 2) == date(2027, 1, 10)
    assert expires_on(date(2024, 2, 29), 2) == date(2026, 2, 28)


def test_status_stages():
    reg = date(2025, 1, 10)  # 만료 2027-01-10
    assert status_for(reg, date(2026, 6, 1), STAGES)[0] == "유효"
    s, exp, days = status_for(reg, date(2026, 11, 1), STAGES)  # 70일 전 → 3개월 단계
    assert (s, exp, days) == ("만료 임박", date(2027, 1, 10), 70)
    assert status_for(reg, date(2026, 12, 20), STAGES)[2] == 21  # 1개월 단계
    assert status_for(reg, date(2027, 1, 10), STAGES)[0] == "만료 임박"  # 만료일 당일까지 유효
    assert status_for(reg, date(2027, 1, 11), STAGES)[0] == "만료"


def test_unknown_registration_is_check_needed():
    assert status_for(None, date(2026, 11, 25), STAGES) == ("확인 필요", None, None)


@pytest.fixture()
def db(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("ALERT_DAYS_BEFORE", "90,30")
    monkeypatch.setenv("FACTORY_CODE_VALID_YEARS", "2")
    from app.core.config import get_settings

    get_settings.cache_clear()
    from app.core.storage import local_db

    local_db.migrate()
    yield
    get_settings.cache_clear()


def test_list_marks_unknown_and_alert_sent_once(db, monkeypatch):
    from app.a2_registry.alerts import service as alerts
    from app.a2_registry.factory_codes import service
    from app.core.storage import gmail
    from app.core.storage import work_db_more as store

    today = date(2026, 11, 25)
    # 12/04: 가상 샘플은 목록에 안 나온다 → 실적에서 온 가상 코드 하나를 직접 넣는다
    store.save_factory(
        {
            "code": "ZZ000000001",
            "name": "가상 공장",
            "address": "",
            "source": "실적",
            "registered_on": None,
            "expires_on": None,
            "status": "확인 필요",
        }
    )
    store.save_factory(
        {
            "code": "ZZ000000002",
            "name": "샘플",
            "address": "",
            "source": service.SAMPLE_SOURCE,
            "registered_on": None,
            "expires_on": None,
            "status": "확인 필요",
        }
    )
    rows = {f.code: f for f in service.list_factories(today=today)}
    assert list(rows) == ["ZZ000000001"], "가상 샘플(samples) 줄은 숨긴다"
    code = sorted(rows)[0]
    assert rows[code].status == "확인 필요" and rows[code].expires_on is None

    # 등록일 2024-12-20 → 만료 2026-12-20, 25일 남음 → 1개월 단계
    got = service.update_registered_on(code, "2024-12-20", today=today)
    assert (got.expires_on, got.status, got.days_left) == ("2026-12-20", "만료 임박", 25)

    items = [a for a in alerts.expiring(None, today=today) if a.kind == "factory_code"]
    assert [(a.record_no, a.stage, a.sent) for a in items] == [(code, 30, False)]

    sent_mail: list[str] = []
    monkeypatch.setattr(gmail, "configured", lambda: (True, ""))
    monkeypatch.setattr(gmail, "send", lambda subject, body: (sent_mail.append(body) or True, ""))
    monkeypatch.setattr(gmail, "recipients", lambda: ["test@example.com"])
    assert alerts.send(None, "전체", today=today)["sent"] >= 1
    assert "[해외제조업소 코드]" in sent_mail[0]
    # 같은 코드·같은 단계는 다시 보내지 않는다
    assert alerts.send(None, "전체", today=today)["sent"] == 0


def test_code_variants_extra_zero_first():
    from app.a2_registry.factory_codes.service import code_variants

    assert code_variants("AB123456789") == []  # 맞는 형식
    assert code_variants("AB1230456789") == ["AB123456789"]  # 0 묶음만 줄임
    assert code_variants("AB1000045678") == ["AB100045678"]  # 가운데 0 묶음 0000 → 000
    assert code_variants("AB12000006789") == ["AB120006789"]  # 0이 둘 더
    assert code_variants("AB10045678") == ["AB100045678"]  # 0이 하나 빠짐 → 0 묶음 늘림
    assert code_variants("AB12345678") == []  # 0이 없으면 끼울 곳 없음(확인 필요)


def test_name_queries():
    from app.a2_registry.factory_codes.service import name_queries

    q = name_queries("Test Kitchen Ware Co., Ltd.")
    assert (
        q[0] == "Test Kitchen Ware Co., Ltd." and "TEST KITCHEN WARE" in q and "TEST KITCHEN" in q
    )


def test_refresh_fixes_ten_digit_code_and_manual_expires(db):
    from app.a2_registry.factory_codes import service
    from app.core.storage import work_db_more as store

    base = {
        "name": "",
        "address": "",
        "registered_on": None,
        "expires_on": None,
        "status": "확인 필요",
    }
    store.save_factory({**base, "code": "ZZ1230456789", "source": "실적"})
    store.save_factory({**base, "code": "ZZ999999999", "source": "실적"})

    def fake(code: str) -> dict:
        return {"expires_on": "2027-05-01", "name": "가상"} if code == "ZZ123456789" else {}

    got = service.refresh_from_mfds(lookup=fake, today=date(2026, 12, 4))
    assert got["fixed"] == [{"code": "ZZ1230456789", "site_code": "ZZ123456789"}]
    assert "ZZ999999999" in got["failed"]
    m = service.set_expires("ZZ999999999", "2027-01-31", today=date(2026, 12, 4))
    assert (m.expires_on, m.status) == ("2027-01-31", "만료 임박")
    rows = {f.code: f for f in service.list_factories(today=date(2026, 12, 4))}
    assert rows["ZZ1230456789"].expires_on == "2027-05-01"


def test_refresh_finds_by_name_when_code_wrong(db):
    from app.a2_registry.factory_codes import service
    from app.core.storage import work_db_more as store

    base = {
        "address": "",
        "registered_on": None,
        "expires_on": None,
        "status": "확인 필요",
        "source": "실적",
    }
    store.save_factory({**base, "code": "ZZ000000009", "name": "가상 공장"})
    store.save_factory(
        {**base, "code": "ZZ000000008", "name": "둘 공장", "address": "1 TEST ROAD CITY"}
    )

    def search(name: str) -> list[dict]:
        if name == "가상 공장":
            return [
                {"code": "ZZ111111111", "name": name, "address": "", "expires_on": "2028-01-01"}
            ]
        return [
            {
                "code": "ZZ222222222",
                "name": name,
                "address": "1 Test Road, City",
                "expires_on": "2027-02-02",
            },
            {
                "code": "ZZ333333333",
                "name": name,
                "address": "9 OTHER ST",
                "expires_on": "2027-03-03",
            },
        ]

    got = service.refresh_from_mfds(lookup=lambda _c: {}, today=date(2026, 12, 4), search=search)
    assert {b["site_code"] for b in got["by_name"]} == {"ZZ111111111", "ZZ222222222"}
    rows = {f.code: f for f in service.list_factories(today=date(2026, 12, 4))}
    assert rows["ZZ000000008"].expires_on == "2027-02-02"


def test_refresh_prefers_existing_code_in_list(db):
    from app.a2_registry.factory_codes import service
    from app.core.storage import work_db_more as store

    base = {
        "name": "",
        "address": "",
        "registered_on": None,
        "status": "확인 필요",
        "source": "실적",
    }
    store.save_factory(
        {**base, "code": "ZZ100045678", "expires_on": "2027-09-09", "source": service.MFDS_SOURCE}
    )
    store.save_factory({**base, "code": "ZZ1000045678", "expires_on": None})
    got = service.refresh_from_mfds(
        lookup=lambda _c: {}, today=date(2026, 12, 4), search=lambda _n: []
    )
    assert {"code": "ZZ1000045678", "site_code": "ZZ100045678"} in got["fixed"]


def test_missing_codes(monkeypatch):
    from app.a2_registry.factory_codes import service
    from app.core.schema.history import C_MAKER, HistoryRow
    from app.core.storage import work_db

    a = HistoryRow(row_id="1", shipper_id="T", model="111")
    a.set_ai(C_MAKER, "ABC CERAMICS CO., LTD", [])
    b = HistoryRow(row_id="2", shipper_id="T", model="222")
    b.set_ai(C_MAKER, "XYZ LTD (CN0001)", [])
    monkeypatch.setattr(work_db, "list_rows", lambda sid=None: [a, b])
    got = service.missing_codes("T")
    assert [g["name"] for g in got] == ["ABC CERAMICS CO., LTD"]
    assert got[0]["models"] == ["111"]
