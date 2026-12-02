"""연결 설정 화면: 지금은 설정돼 있는데 예전 '설정 없음(off)' 검사 결과가 남아 있으면 버린다,
지금 기능에서 안 쓰는 연결은 'optional'·'later'로 알린다 (12/01). 키 값은 다루지 않는다."""

from app.core import connections


def test_stale_off_result_is_dropped_when_configured(monkeypatch):
    monkeypatch.setattr(
        connections,
        "_load_results",
        lambda: {
            "openai": {"state": "off", "message": "OPENAI_API_KEY 없음", "checked_at": "x"},
            "drive": {"state": "ok", "message": "연결됨", "checked_at": "y"},
        },
    )
    monkeypatch.setattr(connections, "configured", lambda key: (key in ("openai", "drive"), ""))
    monkeypatch.setattr(connections, "_ai_block", lambda key, last: {})
    rows = {r["key"]: r for r in connections.status()["rows"]}
    assert rows["openai"]["last"] is None  # 지난 'off'는 버림 → 화면은 '키 있음 · 검사 전'
    assert rows["drive"]["last"]["state"] == "ok"  # 실제 검사 결과는 그대로
    assert rows["law"]["need"] == "optional" and rows["foodsafety"]["need"] == "optional"
    assert rows["gmail"]["need"] == "later" and rows["openai"]["need"] == "required"
