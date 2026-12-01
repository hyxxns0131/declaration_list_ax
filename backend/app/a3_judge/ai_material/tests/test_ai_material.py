"""12/01: 못 맞춘 라벨 표기 → 전에 고른 값(기억) → AI 후보(누를 때만, 공식 코드명만). 가상 값."""

from app.a3_judge.ai_material import candidates, learn


def test_remember_recall_forget(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "_path", lambda sid: tmp_path / f"{sid}.json")
    assert learn.recall("A", "트라이탄") == ""
    learn.remember("A", "트라이 탄", "폴리에스터")
    assert learn.recall("A", "트라이탄") == "폴리에스터"  # 띄어쓰기 차이는 같게
    assert learn.recall("B", "트라이탄") == ""  # 화주별
    assert learn.forget("A", "트라이탄") and learn.recall("A", "트라이탄") == ""


def test_ai_only_when_asked_and_only_official_names(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "_path", lambda sid: tmp_path / f"{sid}.json")
    monkeypatch.setattr(
        candidates, "load_known_names", lambda: frozenset({"폴리에스터", "폴리프로필렌"})
    )
    sent = []

    def fake(name, ver, inputs, schema, **kw):
        sent.append(inputs)
        return schema(
            candidates=[
                {"code_name": "폴리에스터", "reason": "상표명"},
                {"code_name": "지어낸이름"},
            ]
        )

    monkeypatch.setattr(candidates.llm, "call_structured", fake)
    out = candidates.suggest("A", "트라이탄")
    assert out["candidates"] == [] and sent == []  # 누르기 전에는 AI 안 부름
    out = candidates.suggest("A", "트라이탄", use_ai=True)
    assert [c["code_name"] for c in out["candidates"]] == ["폴리에스터"]  # 목록 밖 이름은 버림
    assert sent[0]["term"] == "트라이탄"  # 낱말 하나만 보냄


def test_ai_off_returns_note(tmp_path, monkeypatch):
    monkeypatch.setattr(learn, "_path", lambda sid: tmp_path / f"{sid}.json")
    monkeypatch.setattr(candidates, "load_known_names", lambda: frozenset({"폴리에스터"}))
    monkeypatch.setattr(candidates.llm, "call_structured", lambda *a, **k: None)
    out = candidates.suggest("A", "트라이탄", use_ai=True)
    assert out["candidates"] == [] and "AI 후보를 받지 못함" in out["note"]
