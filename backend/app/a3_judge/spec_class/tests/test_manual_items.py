from app.a3_judge.spec_class import manual_items
from app.a3_judge.spec_class.judge_report import HUMAN, OK, SampleTest, judge_sample
from app.core.config import get_settings

TABLE = {
    "도자기제": [
        {
            "depth_min_cm": 2.5,
            "heat": True,
            "unit": "volume",
            "limits": {"납": 0.5, "카드뮴": 0.05, "비소": 0.05},
        },
        {
            "depth_min_cm": 2.5,
            "heat": False,
            "unit": "volume",
            "limits": {"납": 2.0, "카드뮴": 0.5},
        },
    ]
}


def _s(**extra) -> SampleTest:
    lim = {"납": 0.5, "카드뮴": 0.05, **extra.get("lim", {})}
    res = {"납": "0.0", "카드뮴": "0.00", **extra.get("res", {})}
    return SampleTest(
        material="도자기제",
        unit="mg/L",
        limits=lim,
        results=res,
        record_no="R1",
        manual=extra.get("manual", []),
    )


def test_gap_has_table_limit():
    r = judge_sample(_s(), TABLE)
    assert r.outcome == HUMAN and r.missing == ["비소"] and r.missing_limits == {"비소": 0.05}


def test_manual_item_fills_gap():
    r = judge_sample(_s(lim={"비소": 0.05}, res={"비소": "0.00"}, manual=["비소"]), TABLE)
    assert r.outcome == OK and r.manual == ["비소"] and not r.missing


def test_store_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(type(get_settings()), "data_path", property(lambda _s: tmp_path))
    manual_items.put(
        "B", "R1", "도자기제", "비소", manual_items.ManualItem(limit=0.05, result="0.00")
    )
    got = manual_items.items_for("B", "R1", "도자기제")
    assert got["비소"].result == "0.00" and got["비소"].at
    assert manual_items.remove("B", "R1", "도자기제", "비소")
    assert manual_items.items_for("B", "R1", "도자기제") == {}


def test_lead_or_antimony_gap_also_offered():
    """납·카드뮴(2단계)이나 법랑 안티몬이 없어도 같은 입력 칸이 뜬다 — 기준값은 하나로 모일 때만 채움."""
    t = {
        "법랑": [
            {
                "depth_min_cm": 2.5,
                "unit": "volume",
                "limits": {"납": 0.8, "카드뮴": 0.07, "안티몬": 0.7},
            }
        ]
    }
    s = SampleTest(material="법랑", unit="mg/L", limits={"납": 0.8, "카드뮴": 0.07}, record_no="R1")
    r = judge_sample(s, t)
    assert r.outcome == HUMAN and r.missing == ["안티몬"] and r.missing_limits == {"안티몬": 0.7}
