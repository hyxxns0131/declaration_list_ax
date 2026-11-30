"""③ 신고건 사람이 고치기: 새 신고건으로 나누기 → 다시 계산해도 유지 → 합치기 → 되돌리기 (HS 결정 11/30).
가상 샘플 A만, 외부 API 없음."""

from tests.e2e.test_p0_flow import SAMPLES, _files, client  # noqa: F401


def _up(client, name: str) -> None:  # noqa: F811
    r = client.post(
        "/api/reader/upload", data={"shipper_id": "A"}, files=_files(SAMPLES / "A" / name)
    )
    assert r.status_code == 200, r.text


def _decls(client) -> dict[str, dict]:  # noqa: F811
    out = client.get("/api/judge/declarations", params={"shipper_id": "A"}).json()
    return {d["declaration_id"]: d for d in out}


def _rows(client) -> dict[str, dict]:  # noqa: F811
    return {r["row_id"]: r for r in client.get("/api/history", params={"shipper_id": "A"}).json()}


def test_split_keep_merge_undo(client):  # noqa: F811
    _up(client, "BL-TEST-004")
    rows = _rows(client)
    rid = next(iter(rows))
    old = rows[rid]["declaration_id"]

    r = client.post(
        "/api/history/groups/move", json={"shipper_id": "A", "row_ids": [rid], "target": "new"}
    )
    assert r.status_code == 200, r.text
    new = r.json()["declaration_id"]
    assert new != old
    d = _decls(client)[new]
    assert d["manual"] is True and d["row_ids"] == [rid]
    assert any("수동 조정" in w for w in d["warnings"])
    row = _rows(client)[rid]
    assert row["group_override"] == new and row["group_note"].startswith("MANUAL")

    # 자동 다시 계산(새로고침·대조)이 사람 결정을 덮지 않는다
    assert client.post("/api/history/refresh", params={"shipper_id": "A"}).status_code == 200
    assert _rows(client)[rid]["declaration_id"] == new

    # 합치기: 새 신고건을 다른 신고건으로
    other = next(did for did in _decls(client) if did != new)
    r = client.post(
        "/api/history/groups/merge", json={"shipper_id": "A", "from_id": new, "into_id": other}
    )
    assert r.status_code == 200, r.text
    assert _rows(client)[rid]["declaration_id"] == other
    assert new not in _decls(client)

    # 되돌리기: 자동 묶기로
    r = client.post("/api/history/groups/undo", json={"shipper_id": "A", "declaration_id": other})
    assert r.status_code == 200, r.text
    assert all(not x["group_override"] for x in _rows(client).values())
    assert not any(d["manual"] for d in _decls(client).values())


def test_unknown_target_and_bad_rows_are_refused(client):  # noqa: F811
    _up(client, "BL-TEST-004")
    rid = next(iter(_rows(client)))
    r = client.post(
        "/api/history/groups/move", json={"shipper_id": "A", "row_ids": [rid], "target": "A-D999"}
    )
    assert r.status_code == 404
    r = client.post(
        "/api/history/groups/move", json={"shipper_id": "A", "row_ids": ["nope"], "target": "new"}
    )
    assert r.status_code == 404
