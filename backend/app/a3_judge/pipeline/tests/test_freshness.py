"""12/01: 탭 4를 열 때 바뀐 게 없으면 다시 판단하지 않는다."""

from app.a3_judge.pipeline import freshness


def test_unchanged_until_inputs_change(tmp_path, monkeypatch):
    state = {"rows": ["a"]}
    monkeypatch.setattr(freshness, "_path", lambda: tmp_path / "judge_state.json")
    monkeypatch.setattr(freshness, "fingerprint", lambda sid: str(state["rows"]))
    assert not freshness.unchanged("A")  # 처음엔 판단
    freshness.remember("A")
    assert freshness.unchanged("A")  # 그대로면 건너뜀
    state["rows"].append("b")
    assert not freshness.unchanged("A")  # 바뀌면 다시
