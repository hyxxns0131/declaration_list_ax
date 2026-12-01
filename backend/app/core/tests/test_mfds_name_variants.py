"""식약처 해외제조업소 조회: 'CO., LTD.'와 'CO.,LTD.' 표기 차이로 못 찾던 문제(12/01). 실제 접속 없이 가짜 _call, 가상 이름."""

from app.core import mfds


def test_name_queries_order():
    q = mfds.name_queries("SAMPLE KITCHEN TECHNOLOGY CO., LTD.")
    assert q == [
        "SAMPLE KITCHEN TECHNOLOGY CO., LTD.",
        "SAMPLE KITCHEN TECHNOLOGY CO.,LTD.",
        "SAMPLE",
    ]


def test_factories_retries_tight_spelling(monkeypatch):
    registered = "SAMPLE KITCHEN TECHNOLOGY CO.,LTD."
    asked: list[str] = []

    def fake_call(path, key, **params):
        name = params["OCTR_MNFT_BSSH_NM"]
        asked.append(name)
        if name in (registered, "SAMPLE"):  # API는 글자 그대로만 찾는다
            return [
                {
                    "OCTR_MNFT_BSSH_CD": "X0001",
                    "OCTR_MNFT_BSSH_NM": registered,
                    "OCTR_MNFT_BSSH_ADDR": "A ROAD",
                },
                {
                    "OCTR_MNFT_BSSH_CD": "X0002",
                    "OCTR_MNFT_BSSH_NM": "SAMPLE OTHER CO.,LTD.",
                    "OCTR_MNFT_BSSH_ADDR": "B",
                },
            ]
        return []

    monkeypatch.setattr(mfds, "_call", fake_call)
    monkeypatch.setattr(mfds.store, "cache_get", lambda *a, **k: [])  # 예전 빈 결과는 다시 찾음
    monkeypatch.setattr(mfds.store, "cache_put", lambda *a, **k: None)
    got = mfds.factories("SAMPLE KITCHEN TECHNOLOGY CO., LTD.")
    assert [f["code"] for f in got] == ["X0001"]  # 이름이 다른 공장은 빼고
    assert asked == ["SAMPLE KITCHEN TECHNOLOGY CO., LTD.", registered]
