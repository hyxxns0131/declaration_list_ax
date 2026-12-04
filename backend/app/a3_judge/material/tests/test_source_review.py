"""📎 자료 확인(가상 값). 기존 도구 예: INNER POT, 신고서 '금속제(불소수지도장)', 라벨에 고무제·알루미늄."""

from datetime import date

from app.a3_judge.material.source_review import review, split_part

LABEL = [
    "내솥=금속제(불소수지도장)",
    "DET COVER ASSY=알루미늄",
    "DET COVER ASSY (패킹 부위)=고무제",
]


def test_split_part():
    assert split_part("패킹: 고무제") == ("패킹", "고무제")
    assert split_part("고무제") == ("", "고무제")


def test_review_unmodeled_inner_pot():
    out = review(
        date(2026, 11, 19), "", "INNER POT",
        ("202600000001", ["금속제(불소수지도장)"]), LABEL, ["금속제(불소수지도장)"],
    )  # fmt: skip
    assert (
        out["lines"][0]
        == "📎 자료 확인 (2026-11-19, 영문 제품명 'INNER POT' 자료 - 모델 코드 없는 행)"
    )
    assert out["lines"][1] == "수입신고서(202600000001): 금속제(불소수지도장)"
    w = out["warnings"]
    assert "한글라벨에만 알루미늄, 고무제" in w[0] and w[0].endswith("→ 확인 필요")
    assert w[1].startswith("칸 재질에 없는 자료 재질: 알루미늄, 고무제")
    assert out["note"]


def test_review_all_same_no_warning():
    out = review(date(2026, 11, 19), "AB-1", "POT", ("1", ["고무제"]), ["패킹=고무제"], ["고무제"])
    assert out["warnings"] == [] and out["note"] is None
    assert "모델 코드 없는 행" not in out["lines"][0]


def test_review_no_sources():
    assert review(date(2026, 11, 19), "", "X", None, [], [])["lines"] == []
