"""부위별 색 비교: 검체 안쪽 ↔ 현품 내색, 바깥쪽 ↔ 외색. 가상 값."""

from datetime import date

from app.a3_judge.color.check import check_record, part_side
from app.a3_judge.record_pick.rank import choose_record
from app.core.schema.record import Record, SamplePart


def rec(*parts: tuple[str, str], no="R-1") -> Record:
    return Record(
        record_no=no,
        factory_code="CN9",
        materials=["도자기제"],
        approved_on="2025-05-24",
        sample_parts=[SamplePart(material="도자기제", part=p, color=c) for p, c in parts],
        products=["X"],
    )


def test_part_side():
    assert part_side("그릇 외부") == "outer" and part_side("바깥 면") == "outer"
    assert (
        part_side("그릇 내부") == "inner"
        and part_side("") == "inner"
        and part_side("몸체") == "inner"
    )


def test_inner_and_outer_both_same():
    r = rec(("그릇 내부", "흰색"), ("그릇 외부", "파랑"))
    c = check_record(r, "WHITE", "BLUE")
    assert c.ok is True and {s.side: s.verdict for s in c.sides} == {
        "inner": "same",
        "outer": "same",
    }


def test_outer_differs_names_the_part():
    r = rec(("그릇 내부", "흰색"), ("그릇 외부", "파랑"))
    c = check_record(r, "WHITE", "RED")
    assert c.ok is False and c.different_parts() == "그릇 외부"


def test_outer_color_missing_is_unknown():
    """현품 외색 기록이 없으면 바깥쪽은 판단 못 함 → 확인 필요."""
    c = check_record(rec(("그릇 내부", "흰색"), ("그릇 외부", "파랑")), "WHITE", "")
    assert c.ok is None


def test_old_behaviour_without_parts():
    """부위가 없으면 예전처럼 내색과 비교(세트 제품: 검체 색 하나라도 같으면 같음)."""
    r = rec(("", "노랑"), ("", "파랑"))
    assert check_record(r, "BLUE").ok is True
    assert check_record(r, "WHITE").ok is False


def test_choose_record_message_uses_part():
    r = rec(("그릇 내부", "흰색"), ("그릇 외부", "파랑"), no="R-9")
    out = choose_record(
        [r],
        ["도자기제"],
        "CN9",
        "",
        "도자기 그릇(X)",
        date(2026, 11, 30),
        color="WHITE",
        color_check=True,
        outer_color="RED",
    )
    assert out.record_no == "" and out.precise_needed
    assert out.note == "R-9실적과 그릇 외부 부분의 색상이 달라 추가 정밀검사 필요"
    c = out.candidates[0]
    assert c["status"] == "제외" and "그릇 외부 파랑 ↔ 현품 RED" in c["reason"]
