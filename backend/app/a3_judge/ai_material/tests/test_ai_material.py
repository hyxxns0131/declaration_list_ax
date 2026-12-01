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


def test_apply_memory_overrides_and_fills(tmp_path, monkeypatch):
    """12/01: 담당자가 저장한 값은 못 맞춘 표기를 채우고, 프로그램이 맞춘 값보다 먼저 보인다."""
    monkeypatch.setattr(learn, "_path", lambda sid: tmp_path / f"{sid}.json")
    learn.remember("A", "트라이탄", "폴리에스터")
    learn.remember("A", "금속제(스테인레스 스틸)", "스테인레스")
    out = learn.apply_memory(
        "A",
        [
            {"raw": "트라이탄", "code_name": "", "how": "못 맞춤"},
            {"raw": "금속제(스테인레스 스틸)", "code_name": "철합금제", "how": "표기 차이"},
            {"raw": "폴리프로필렌", "code_name": "폴리프로필렌", "how": "코드명 그대로"},
        ],
    )
    assert [t["code_name"] for t in out] == ["폴리에스터", "스테인레스", "폴리프로필렌"]
    assert out[0]["how"] == out[1]["how"] == "전에 고른 값(담당자)"
