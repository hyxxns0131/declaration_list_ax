from app.a3_judge.factory import ai_match
from app.a3_judge.factory.ai_match import AiFactoryAnswer, AiVerdict, compare

C = [
    {"code": "F1", "address": "DONGCHENG IND ZONE", "score": 0.4},
    {"code": "F2", "address": "X RD", "score": 0.3},
]


def test_no_address():
    assert not compare("", C)["ok"]


def test_ai_off(monkeypatch):
    monkeypatch.setattr(ai_match.llm, "call_structured", lambda *a, **k: None)
    out = compare("DONG CHENG INDUSTRIAL ZONE", C)
    assert not out["ok"] and "직접 확인" in out["note"]


def test_pick_only_when_one_same_and_in_list(monkeypatch):
    ans = AiFactoryAnswer(
        pick="F1",
        results=[AiVerdict(code="F1", verdict="same"), AiVerdict(code="F9", verdict="same")],
    )
    monkeypatch.setattr(ai_match.llm, "call_structured", lambda *a, **k: ans)
    out = compare("DONG CHENG INDUSTRIAL ZONE", C)
    assert out["pick"] == "F1" and [r["code"] for r in out["results"]] == ["F1"]


def test_two_same_no_pick(monkeypatch):
    ans = AiFactoryAnswer(
        pick="F1",
        results=[AiVerdict(code="F1", verdict="same"), AiVerdict(code="F2", verdict="same")],
    )
    monkeypatch.setattr(ai_match.llm, "call_structured", lambda *a, **k: ans)
    assert compare("A", C)["pick"] == ""
