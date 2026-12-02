"""② 1차 확인 화면: 서류별 읽은 값 4묶음, 상태 글자, 다름이 묶음 맨 위 (HS 요청 12/01). 가상 샘플 A만."""

from tests.e2e.test_conflicts_only import _up
from tests.e2e.test_p0_flow import client  # noqa: F401


def test_review_has_four_sections_with_states(client):  # noqa: F811
    _up(client, "BL-TEST-004")
    rows = client.get("/api/history", params={"shipper_id": "A"}).json()
    rid = rows[0]["row_id"]
    out = client.get(f"/api/history/{rid}/review").json()
    titles = [s["title"] for s in out["sections"]]
    assert titles == ["선적 기본", "제조사", "품목", "합계·대조"]
    allowed = {"일치", "다름", "해결됨", "참고", "값 없음"}
    for s in out["sections"]:
        states = [r["status"] for r in s["rows"]]
        assert set(states) <= allowed
        # 다름은 묶음 맨 위에 모인다
        if "다름" in states:
            k = states.index("다름")
            assert (
                all(x == "다름" for x in states[: k + 1])
                and "다름" not in states[states.count("다름") :]
            )
        for r in s["rows"]:
            assert set(r["values"]) == {"CI", "PL", "BL", "CO", "UNIPASS", "LIST"}
    basic = {r["label"]: r for r in out["sections"][0]["rows"]}
    assert basic["B/L 번호"]["values"]["BL"] == "BLTEST004"


def test_each_panel_row_has_final_value_and_reason(client):  # noqa: F811
    _up(client, "BL-TEST-004")
    rid = client.get("/api/history", params={"shipper_id": "A"}).json()[0]["row_id"]
    out = client.get(f"/api/history/{rid}/review").json()
    reasons = {r["final"]["why"] for s in out["sections"] for r in s["rows"]}
    assert "리스트에 안 씀" in reasons  # 예: 인보이스 번호
    basic = {r["label"]: r for r in out["sections"][0]["rows"]}
    assert basic["B/L 번호"]["final"]["value"] == "BLTEST004"
    assert basic["B/L 번호"]["final"]["why"] in ("서류 일치", "B/L에서 채택", "인보이스에서 채택")
    totals = {r["label"] for r in out["sections"][3]["rows"]}
    assert "반입 수량(유니패스) ↔ B/L 포장 수" in totals  # 참고 줄(고를 것 아님)
