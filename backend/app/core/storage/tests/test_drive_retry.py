"""구글 API 한도 재시도(LSY 12/03)."""

import httpx

from app.core.storage import drive


def _resp(status: int, body: dict | None = None, headers: dict | None = None) -> httpx.Response:
    return httpx.Response(
        status, json=body or {}, headers=headers or {}, request=httpx.Request("GET", "https://x")
    )


def _run(monkeypatch, answers):
    calls, waits = [], []

    def get(url, **kw):
        calls.append(url)
        a = answers[len(calls) - 1]
        if isinstance(a, Exception):
            raise a
        return a

    monkeypatch.setattr(drive.httpx, "get", get)
    monkeypatch.setattr(drive, "_sleep", waits.append)
    return calls, waits


def test_429_then_ok(monkeypatch):
    calls, waits = _run(monkeypatch, [_resp(429), _resp(429), _resp(200, {"ok": 1})])
    r = drive.google_request("GET", "https://x")
    assert r.status_code == 200 and len(calls) == 3 and waits == [1.0, 2.0]


def test_403_rate_limit_retries_but_403_permission_does_not(monkeypatch):
    rate = _resp(403, {"error": {"errors": [{"reason": "userRateLimitExceeded"}]}})
    calls, _ = _run(monkeypatch, [rate, _resp(200)])
    assert drive.google_request("GET", "https://x").status_code == 200 and len(calls) == 2
    calls, _ = _run(monkeypatch, [_resp(403, {"error": {"errors": [{"reason": "forbidden"}]}})])
    assert drive.google_request("GET", "https://x").status_code == 403 and len(calls) == 1


def test_gives_up_after_four_retries(monkeypatch):
    calls, waits = _run(monkeypatch, [_resp(503)] * 5)
    assert drive.google_request("GET", "https://x").status_code == 503
    assert len(calls) == 5 and waits == [1.0, 2.0, 4.0, 8.0]


def test_retry_after_header_and_connection_error(monkeypatch):
    calls, waits = _run(
        monkeypatch, [_resp(429, headers={"retry-after": "5"}), httpx.ConnectError("x"), _resp(200)]
    )
    assert drive.google_request("GET", "https://x").status_code == 200
    assert waits == [5.0, 2.0]


def test_404_not_retried(monkeypatch):
    calls, _ = _run(monkeypatch, [_resp(404)])
    assert drive.google_request("GET", "https://x").status_code == 404 and len(calls) == 1
