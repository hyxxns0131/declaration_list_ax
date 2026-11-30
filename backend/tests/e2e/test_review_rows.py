"""화면 ② 목록: '해결됨' 필터에 해결한 행이 보이고, 필터 숫자 = 목록 개수 (HS 요청 11/27). 가상 샘플 A. 담당: KHS"""

from tests.e2e.test_list_crosscheck import CART, _row, _up
from tests.e2e.test_p0_flow import client  # noqa: F401


def _list(client) -> dict:  # noqa: F811
    r = client.get("/api/history/review-rows", params={"shipper_id": "A"})
    assert r.status_code == 200, r.text
    return r.json()


def test_resolved_row_shows_in_done_filter_and_counts_match(client):  # noqa: F811
    _up(client, "BL-TEST-004")
    rid = _row(client, "BLTEST004", "RC-200")["row_id"]
    before = _list(client)
    assert before["counts"]["done"] == 0
    r = client.patch(
        f"/api/history/{rid}/resolve",
        json={"choices": [{"item": CART, "source": "PL", "memo": "PL이 맞음"}]},
    )
    assert r.status_code == 200, r.text
    out = _list(client)
    rows = out["rows"]
    # 필터 숫자 = 그 필터로 걸러진 목록 개수
    assert out["counts"]["open"] == sum(1 for x in rows if x["open_row"])
    assert out["counts"]["done"] == sum(1 for x in rows if x["done_row"])
    assert out["counts"]["all"] == len(rows)
    # 미해결 항목(인보이스 합계)이 같이 있어도 '해결됨' 필터에 보인다
    mine = next(x for x in rows if x["row_id"] == rid)
    assert mine["done_row"] and CART in mine["done"]
    assert out["counts"]["done"] >= 1
    # 선적 건 요약(항목 수)도 같은 결과에서
    assert out["by_bl"]["BLTEST004"]["done_items"] >= 1
    # 인보이스 합계(검역이력 칸 아님)는 고를 것에 없다 — 참고로만(HS 결정 11/30)
    assert not any("인보이스 합계" in i for x in rows for i in x["open"])
    # 이름이 비는 행 없음
    assert all(x["label"] for x in rows)


def test_reference_items_are_not_picks(client):  # noqa: F811
    """시트 칸이 없는 선적 건 항목(인보이스 합계 등)은 서류끼리 달라도 '참고'로만 보이고 고를 것에 세지 않는다
    (HS 결정 11/30: 상충하는 값만 고른다)."""
    _up(client, "BL-TEST-004")
    out = _list(client)
    assert not any("인보이스 합계" in i for x in out["rows"] for i in x["open"])
    item = "CI 금액 TOTAL (시트 칸 = 줄 합)"
    rid = next(x["row_id"] for x in out["rows"] if x["bl"] == "BLTEST004")
    rv = client.get(f"/api/history/{rid}/review").json()
    st = [i["status"] for i in rv["items"] if i["item"] == item]
    assert st in ([], ["참고"])
