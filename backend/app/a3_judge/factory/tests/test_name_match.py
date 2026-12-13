"""제조업소 회사명 표기 차이(LSY 12/03). 가상 회사명만."""

from app.a3_judge.factory import candidates
from app.a3_judge.factory.name_match import core_name, name_score, name_variants, same_company


def test_form_words_ignored():
    assert core_name("Demo Electric Co., Ltd.") == "DEMO ELECTRIC"
    assert same_company("DEMO ELECTRIC CO.,LTD", "Demo Electric Company Limited")
    assert same_company("DEMOELECTRIC LIMITED", "Demo Electric Co., Ltd.")
    assert not same_company("DEMO ELECTRIC CO., LTD.", "DEMO KITCHEN CO., LTD.")


def test_score_partial():
    assert name_score("DEMO ELECTRIC CO LTD", "DEMO ELECTRICAL APPLIANCE CO LTD") < 1
    assert name_score("DEMO ELECTRIC CO LTD", "DEMO ELECTRIC CORPORATION") == 1


def test_variants_skip_original():
    vs = name_variants("Demo Electric Company Limited")
    assert vs[0] == "DEMO ELECTRIC" and "DEMO ELECTRIC CO., LTD." in vs and len(vs) <= 6
    assert "DEMO ELECTRIC COMPANY LIMITED" not in vs


def test_lookup_retries_with_form_variant(monkeypatch):
    reg = {
        "DEMO ELECTRIC CO., LTD.": [
            {"code": "CN9", "name": "DEMO ELECTRIC CO., LTD.", "address": "x", "status": "정상"}
        ]
    }
    asked: list[str] = []

    def fake(q: str) -> list[dict]:
        asked.append(q)
        return reg.get(q, [])

    monkeypatch.setattr(candidates, "factories", fake)
    got, src = candidates.lookup("Demo Electric Company Limited")
    assert src == "mfds" and got and got[0]["code"] == "CN9"
    assert asked[0] == "Demo Electric Company Limited"


def test_lookup_does_not_take_other_company(monkeypatch):
    monkeypatch.setattr(
        candidates,
        "factories",
        lambda q: (
            [{"code": "CN8", "name": "DEMO KITCHEN CO., LTD.", "address": "", "status": "정상"}]
            if q.startswith("DEMO ELECTRIC")
            else []
        ),
    )
    monkeypatch.setattr(candidates, "_mock", lambda c: [])
    got, _ = candidates.lookup("Demo Electric Company Limited")
    assert not got
