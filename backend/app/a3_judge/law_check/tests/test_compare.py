"""공전 대조 — 가상 성적서(A사·B사 예시 숫자)."""

from app.a3_judge.law_check.compare import CHECK, SUSPECT, WITHIN, Sample, check
from app.a3_judge.spec_class.judge_report import parse_tag, parse_verdicts

# 공전 표(law_table 형식) — 테스트용 가상 표
TABLE = {"유리제": [{"unit": "area", "limits": {"납": 8.0, "카드뮴": 0.7}}]}


def _glass(**kw) -> Sample:
    base = dict(
        material="유리제(가열조리용)",
        unit="µg/cm2",
        limits={"납": 8.0, "카드뮴": 0.7},
        results={"납": "0", "카드뮴": "불검출"},
        verdicts={"납": "적합", "카드뮴": "적합"},
    )
    base.update(kw)
    return Sample(**base)


def test_within():
    got = check([_glass()], TABLE)
    assert got.outcome == WITHIN and not got.flag
    assert "납 8 이하 → 0, 적합" in got.note


def test_report_says_fail():
    got = check([_glass(verdicts={"납": "부적합", "카드뮴": "적합"})], TABLE)
    assert got.outcome == SUSPECT and got.flag


def test_over_limit():
    got = check([_glass(results={"납": "9", "카드뮴": "0"})], TABLE)
    assert got.outcome == SUSPECT and "9 > 기준 8" in got.note


def test_limit_differs_from_law():
    got = check([_glass(limits={"납": 4.0, "카드뮴": 0.7})], TABLE)
    assert got.outcome == CHECK and got.flag and "개정 가능성" in got.note


def test_no_law_or_verdict_is_note_only():
    s = Sample(
        material="폴리프로필렌",
        unit="mg/L",
        limits={"증발잔류물": 30.0},
        results={"증발잔류물": "5"},
    )
    got = check([s], TABLE)
    assert got.outcome == CHECK and not got.flag  # 칸은 그대로, 근거에만


def test_no_numbers_no_result():
    assert check([Sample(material="유리제")], TABLE).outcome == ""


def test_tag_with_verdict():
    part = "바스켓 [단위 µg/cm2 | 납 8 → 0 = 적합 | 카드뮴 0.7 → 불검출 = 적합]"
    unit, limits, results = parse_tag(part)
    assert results == {"납": "0", "카드뮴": "불검출"} and limits["납"] == 8.0
    assert parse_verdicts(part) == {"납": "적합", "카드뮴": "적합"}
