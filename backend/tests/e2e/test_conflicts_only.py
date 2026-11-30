"""② 서류 대조·검수: 서류끼리 다른 값만 사람이 고른다(SAMC 피드백 11/30). 가상 샘플 A만, 외부 API 없음.

- 같은 값·한 서류에만 있는 값은 자동으로 완성된 리스트에 들어간다(사람이 고를 것 아님).
- ② 목록·배지·단계 표시줄의 '고를 것' 숫자는 같은 함수(open_conflicts) 하나로 센다.
- 빈 칸만 있는 행은 ②에 올리지 않는다(③에서 보인다). 고르면 '해결됨', final_value는 다시 대조해도 그대로.
"""

from app.a1_history.crosscheck.service import item
from tests.e2e.test_p0_flow import SAMPLES, _files, _register, client  # noqa: F401

CART = "카톤 수"


def _up(client, name: str) -> dict:  # noqa: F811
    r = client.post(
        "/api/reader/upload", data={"shipper_id": "A"}, files=_files(SAMPLES / "A" / name)
    )
    assert r.status_code == 200, r.text
    return r.json()


def test_agreeing_or_single_document_values_need_no_pick():
    assert item("카톤 수", 12, 12, None, 12, "카톤 수")["different"] is False  # 일치
    assert item("카톤 수", None, 9, None, 9, "카톤 수")["different"] is False  # 한 서류에만
    assert (
        item("카톤 수", None, None, None, None, "카톤 수")["different"] is False
    )  # 아무 데도 없음
    assert item("카톤 수", 8, 9, None, None, "카톤 수")["different"] is True  # 서류끼리 다름


def test_review_lists_only_conflicts_and_counts_match(client):  # noqa: F811
    _up(client, "BL-TEST-004")
    rr = client.get("/api/history/review-rows", params={"shipper_id": "A"}).json()
    assert rr["rows"], "샘플 BL-TEST-004는 카톤 수가 서류끼리 다르다"
    for r in rr["rows"]:
        assert r["open"] or r["done"]  # 빈 칸만 있는 행은 ②에 없다
    open_items = sum(len(r["open"]) for r in rr["rows"])
    badges = client.get("/api/history/badges", params={"shipper_id": "A"}).json()
    steps = client.get("/api/history/steps", params={"shipper_id": "A"}).json()["steps"]
    review = next(s for s in steps if s["key"] == "review")
    assert badges["to_pick"] == open_items == review["remaining"]
    assert badges["review_waiting"] == rr["counts"]["open"]


def test_pick_one_value_resolves_without_confirm_and_survives_recheck(client):  # noqa: F811
    _up(client, "BL-TEST-004")
    before = client.get("/api/history/badges", params={"shipper_id": "A"}).json()["to_pick"]
    ms = client.get("/api/history/mismatches", params={"shipper_id": "A"}).json()
    bad = next(m for m in ms if m["status"] == "불일치" and m["item"] == CART)
    r = client.patch(
        f"/api/history/{bad['row_id']}/resolve",
        json={"choices": [{"item": CART, "source": "PL"}]},
    )
    assert r.status_code == 200, r.text
    assert r.json()["confirmed"] is False  # [확인함] 없이도 해결됨
    after = client.get("/api/history/badges", params={"shipper_id": "A"}).json()["to_pick"]
    assert after == before - 1
    client.post("/api/history/crosscheck", params={"shipper_id": "A"})
    again = client.get("/api/history/badges", params={"shipper_id": "A"}).json()["to_pick"]
    assert again == after  # 다시 대조해도 고른 값 유지
    rows = client.get("/api/history", params={"shipper_id": "A"}).json()
    row = next(x for x in rows if x["row_id"] == bad["row_id"])
    assert row["cells"][CART]["final_value"] == bad["PL"]
