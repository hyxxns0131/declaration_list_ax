"""'자료 폴더 정리' [폴더 선택](12/11 HS) — 모의 Drive(메모리 트리, 실제 Drive 쓰기 없음).
접수: 화주 / 선적서류 / B/L 폴더 / 내부 파일 → 완료: 화주 / 처리완료 / B/L 폴더 / 내부 파일.
A사·B사·신규 화주: 폴더 선택 → 미리보기(쓰기 없음) → 저장 → 접수 조회(화주설정 목록·드라이브에서 가져오기) → 처리완료 이동.
하위 폴더 · 임의 이름 · 기존 폴더 재사용 · 중복 후보 · 동명 충돌 · 부분 실패 · 재시도 · 중복 이동 방지.
처리완료 이동은 dev(12/11 KHS dca0913) 인터페이스 그대로 부른다(이 파일은 그 코드를 고치지 않음):
- 드라이브에서 가져오기 처리 직후: a0_reader sources._move_done → a1_history archive.move_folder_done(폴더 ID).
  지금 dev 동작은 '가져오기 처리 성공 직후' 이동이다 — 검역 업무 전체 완료(신고·승인)를 뜻하지 않는다.
- [처리완료로 옮기기](archive_ready): 완료 조건('자료 추가 필요' 칸 없음) B/L만 archive.move_done(폴더 이름)."""

import hashlib
from io import BytesIO
from json import loads
from types import SimpleNamespace

import httpx
import pytest
from openpyxl import Workbook

from app.a0_reader.sources import service as sources
from app.a1_history.archive import service as archive
from app.a1_history.rows import service as rows_service
from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.drive_folders import service as folders
from app.a4_settings.drive_folders import shipping_upload as ship
from app.a4_settings.drive_folders.tests.test_shipping_upload import (
    BL1,
    BL2,
    BL3,
    bl_doc,
    ci,
    pdf,
    pl,
)
from app.core.errors import AppError
from app.core.storage import drive

FOLDER = drive.FOLDER_MIME
SD = ship.SHIP_DIR
PHOTO = b"\x89PNG fake photo"


def _d(fid: str, name: str) -> dict:
    return {"id": fid, "name": name, "mimeType": FOLDER}


SHIPPERS = {
    # A사: 선적서류 안에 같은 B/L 폴더가 이미 있음(이름 앞에 날짜) + 기본 폴더
    "A": ("a", "A사"),
    # B사: '선적 서류'(띄어쓰기만 다름)·'처리 완료' 기존 폴더
    "B": ("b", "B사"),
    # 신규 화주: 선적서류 폴더 없음(저장 때 하나 만든다)
    "S9": ("c", "C사"),
}


def base_tree() -> dict:
    return {
        "inbox": [_d("a", "A사"), _d("b", "B사"), _d("c", "C사")],
        "a": [
            _d("sa", SD),
            _d("da", "처리완료"),
            _d("pa", "현품사진 및 한글표시 사항"),
            _d("ra", "결과물"),
        ],
        "sa": [_d("ea", f"2026.12 {BL1}")],
        "ea": [
            {
                "id": "old",
                "name": "old memo.pdf",
                "mimeType": "application/pdf",
                "sha256Checksum": "o",
            }
        ],
        "da": [],
        "pa": [],
        "ra": [],
        "b": [_d("sb", "선적 서류"), _d("db", "처리 완료")],
        "sb": [],
        "db": [],
        "c": [_d("dc", "처리완료"), _d("pc", "현품사진 및 한글표시 사항"), _d("rc", "결과물")],
        "dc": [],
        "pc": [],
        "rc": [],
        "w": [],
    }


@pytest.fixture
def mock_drive(monkeypatch):
    st = SimpleNamespace(
        tree=base_tree(),
        posts=0,
        fail_names=set(),
        lost_names=set(),
        patches=[],
        bl_reg=ship.BlRegistry(),
    )
    monkeypatch.setattr(refs, "folder_search_basis", lambda sid: "model")
    monkeypatch.setattr(refs, "registry", lambda sid: refs.Registry())
    monkeypatch.setattr(refs, "_bl_registry", lambda sid: st.bl_reg)
    monkeypatch.setattr(folders, "_headers", dict)
    monkeypatch.setattr(folders, "write_target", lambda sid, h, *a: SHIPPERS[sid])
    monkeypatch.setattr(drive, "list_children", lambda parent, h: list(st.tree.get(parent, [])))
    monkeypatch.setattr(archive, "get_settings", lambda: SimpleNamespace(drive_write_folder_id="w"))

    def request(method, url, *, params=None, **kw):
        if method == "GET" and "q" not in params:  # 폴더 한 개 정보(move_folder_done)
            fid = url.rsplit("/", 1)[-1]
            parent = next(p for p, cs in st.tree.items() if any(c["id"] == fid for c in cs))
            item = next(c for c in st.tree[parent] if c["id"] == fid)
            return httpx.Response(
                200,
                json={"name": item["name"], "parents": [parent]},
                request=httpx.Request(method, url),
            )
        if method == "GET":
            parent = params["q"].split("'")[1]
            return httpx.Response(
                200, json={"files": st.tree.get(parent, [])}, request=httpx.Request(method, url)
            )
        assert method == "PATCH", f"허용하지 않는 요청 {method}"  # 지우기·휴지통 요청이 오면 실패
        fid = url.rsplit("/", 1)[-1]
        add, remove = params["addParents"], params["removeParents"]
        item = next(c for c in st.tree[remove] if c["id"] == fid)
        st.tree[remove] = [c for c in st.tree[remove] if c["id"] != fid]
        st.tree.setdefault(add, []).append(item)
        st.patches.append((fid, add, remove))
        return httpx.Response(
            200, json={"id": fid, "parents": [add]}, request=httpx.Request(method, url)
        )

    def post(url, *, json=None, files=None, **kw):
        st.posts += 1
        fid = f"n{st.posts}"
        req = httpx.Request("POST", url)
        if json:
            st.tree[fid] = []
            st.tree[json["parents"][0]].append(_d(fid, json["name"]))
            return httpx.Response(200, json={"id": fid}, request=req)
        meta = loads(files["metadata"][1])
        if meta["name"] in st.fail_names:
            st.fail_names.discard(meta["name"])
            raise httpx.HTTPStatusError(
                "boom", request=req, response=httpx.Response(500, request=req)
            )
        st.tree[meta["parents"][0]].append(
            {
                "id": fid,
                "name": meta["name"],
                "mimeType": files["file"][2],
                "sha256Checksum": hashlib.sha256(files["file"][1]).hexdigest(),
            }
        )
        if meta["name"] in st.lost_names:  # 올라갔지만 응답을 못 받음
            st.lost_names.discard(meta["name"])
            raise httpx.ReadTimeout("response lost")
        return httpx.Response(200, json={"id": fid}, request=req)

    monkeypatch.setattr(drive, "google_request", request)
    monkeypatch.setattr(httpx, "post", post)
    return st


def entry(name: str, data: bytes, **pick) -> tuple[dict, bytes]:
    """화면과 같게: 폴더 선택 파일 이름 = '폴더/…/파일', JSON 아닌 파일은 내용 확인(sha256)."""
    got = {"name": name, **pick}
    got["sha256"] = ship.inspect_bytes(name.rsplit("/", 1)[-1], data)["sha256"]
    return got, data


def run(sid: str, pairs, *, save: bool = True):
    items = [i for i, _ in pairs]
    first = refs.classify_only(sid, items)
    ok = {f["name"] for f in first["files"] if f["status"] != "need_check"}
    items = [{**i, "send": i["name"] in ok} for i in items]
    preview = refs.plan(sid, items)
    if not save:
        return preview, None
    saved = refs.plan(
        sid, items, key=preview["key"], payloads={i["name"]: d for i, d in pairs if i["name"] in ok}
    )
    return preview, saved


def by(out: dict) -> dict[str, dict]:
    return {f["name"]: f for f in out["files"]}


def kids(tree: dict, parent: str) -> dict[str, dict]:
    return {c["name"]: c for c in tree[parent]}


def bl_folder(n: str = "새 폴더 (2)") -> list[tuple[dict, bytes]]:
    """이름이 임의인 B/L 폴더 하나: CI(B/L 없음, 인보이스 번호) · PL(B/L 칸) · B/L · 하위 폴더 사진."""
    return [
        entry(f"{n}/CI.xlsx", ci("INV-1")),
        entry(f"{n}/PL.xlsx", pl("INV-1", BL1)),
        entry(f"{n}/B-L.pdf", bl_doc(BL1)),
        entry(f"{n}/사진/p1.png", PHOTO),
    ]


@pytest.mark.parametrize(
    "sid, ship_name, folder_name, reused",
    [
        ("A", SD, f"2026.12 {BL1}", True),  # 선적서류 안 같은 B/L 폴더 재사용
        ("B", "선적 서류", BL1, False),  # 기존 '선적 서류' 안 새 B/L 폴더(임의 이름 → B/L 번호)
        ("S9", SD, BL1, False),  # 신규 화주: 선적서류도 새로
    ],
)
def test_folder_select_preview_save_lookup_and_done_move(
    mock_drive, sid, ship_name, folder_name, reused
):
    root, label = SHIPPERS[sid]
    before = {k: list(v) for k, v in mock_drive.tree.items()}
    pairs = bl_folder()
    preview, _ = run(sid, pairs, save=False)
    assert mock_drive.tree == before and mock_drive.posts == 0  # 미리보기는 Drive에 쓰지 않음
    files = by(preview)
    assert {f["status"] for f in files.values()} == {"planned"}
    assert {f["bl"] for f in files.values()} == {BL1}
    base = f"{label}/{ship_name}/{folder_name}"
    assert files["새 폴더 (2)/사진/p1.png"]["targets"][0]["path"] == f"{base}/사진/p1.png"
    assert files["새 폴더 (2)/CI.xlsx"]["targets"][0]["path"] == f"{base}/CI.xlsx"
    assert files["새 폴더 (2)/CI.xlsx"]["bl_folder"] == base
    assert files["새 폴더 (2)/CI.xlsx"]["bl_folder_new"] is (not reused)
    assert files["새 폴더 (2)/사진/p1.png"]["kind"] == "B/L 폴더 안 자료"

    _, saved = run(sid, pairs)
    assert (saved["saved"], saved["failed"], saved["skipped"]) == (4, 0, 0)
    ship_id = kids(mock_drive.tree, root)[ship_name]["id"]
    bl_id = kids(mock_drive.tree, ship_id)[folder_name]["id"]
    assert {"CI.xlsx", "PL.xlsx", "B-L.pdf", "사진"} <= set(kids(mock_drive.tree, bl_id))
    sub = kids(mock_drive.tree, bl_id)["사진"]["id"]
    assert list(kids(mock_drive.tree, sub)) == ["p1.png"]
    # 화주 바로 아래·제품 자료·결과물·처리완료에는 새로 만들지 않음, 업로드만으로 처리완료로 옮기지 않음
    assert [
        c["name"] for c in mock_drive.tree[root] if c["name"] not in before_names(before, root)
    ] == ([SD] if sid == "S9" else [])
    done_id = next(
        c["id"] for c in mock_drive.tree[root] if c["name"].replace(" ", "") == "처리완료"
    )
    assert mock_drive.tree[done_id] == [] and mock_drive.patches == []

    # 접수 조회 ①: 화주설정 접수 목록(walk) — 선적서류 / B/L 폴더 / 파일이 접수 건으로
    entries, _, _ = folders.walk(root, {})
    seen = {(d, c["name"], a) for d, c, a in entries}
    assert (1, ship_name, folders.INTAKE) in seen and (2, folder_name, folders.INTAKE) in seen
    assert (3, "CI.xlsx", folders.INTAKE) in seen
    # 접수 조회 ②: 드라이브에서 가져오기(core 목록) — 선적서류 안 B/L 폴더가 서류 폴더로, 화주 폴더 이름 'A사'로도 그 화주 건
    found = shipment_listing(mock_drive, label)
    assert [label, ship_name, folder_name] in found
    if sid in ("A", "B"):  # dev(6341c3d): 화면 이름 'A사(가전)'의 괄호 앞 'A사'로 같은 화주
        assert sources._matches([label, ship_name, folder_name], sid, f"{label}(표시 이름)")

    # 처리완료 이동(dev: 가져온 폴더 ID로 move_folder_done) — 폴더째(하위 폴더·파일 그대로)
    res = archive.move_folder_done(sid, bl_id, {})
    assert res == {"status": archive.MOVED, "reason": ""}
    assert folder_name in kids(mock_drive.tree, done_id)
    assert folder_name not in kids(mock_drive.tree, ship_id)
    assert list(kids(mock_drive.tree, sub)) == ["p1.png"]
    again = archive.move_folder_done(sid, bl_id, {})  # 중복 이동 방지
    assert again["status"] == archive.ALREADY and len(mock_drive.patches) == 1


def before_names(before: dict, root: str) -> set[str]:
    return {c["name"] for c in before[root]}


def shipment_listing(st, label: str) -> list[list[str]]:
    """core drive.shipment_folders(드라이브에서 가져오기 목록)를 모의 접수 폴더로 부른다."""
    import app.core.storage.drive as d

    saved = (d.status, d.roots, d.google_auth.headers)
    try:
        d.status = lambda: {"ok": True}
        d.roots = lambda: [("inbox", "서류 접수", "inbox")]
        d.google_auth.headers = lambda: {"Authorization": "mock"}
        items, why = d.shipment_folders()
    finally:
        d.status, d.roots, d.google_auth.headers = saved
    assert why == ""
    return [i["path"] for i in items]


def test_parent_folder_with_two_bl_folders_splits_per_bl(mock_drive):
    pairs = [
        entry(f"선적서류/x1/{n}", d)
        for n, d in (("CI.xlsx", ci("INV-1", ["B/L No", BL1])), ("bl.pdf", bl_doc(BL1)))
    ] + [
        entry(f"선적서류/{BL2}/{n}", d)
        for n, d in (("PL.xlsx", pl("INV-2", BL2)), ("p.png", PHOTO))
    ]
    preview, saved = run("B", pairs)
    paths = {n: f["targets"][0]["path"] for n, f in by(preview).items()}
    assert paths["선적서류/x1/CI.xlsx"] == f"B사/선적 서류/{BL1}/CI.xlsx"
    assert paths["선적서류/x1/bl.pdf"] == f"B사/선적 서류/{BL1}/bl.pdf"
    assert paths[f"선적서류/{BL2}/PL.xlsx"] == f"B사/선적 서류/{BL2}/PL.xlsx"
    assert paths[f"선적서류/{BL2}/p.png"] == f"B사/선적 서류/{BL2}/p.png"
    assert saved["saved"] == 4 and sorted(kids(mock_drive.tree, "sb")) == sorted([BL1, BL2])


def test_unknown_bl_holds_only_that_bundle_until_picked(mock_drive):
    pairs = [entry("자료/CI.xlsx", ci("INV-9")), entry("자료/p.png", PHOTO), *bl_folder("ok")]
    preview, _ = run("A", pairs, save=False)
    files = by(preview)
    held = [n for n, f in files.items() if f["status"] == "need_check"]
    assert sorted(held) == ["자료/CI.xlsx", "자료/p.png"]  # 묶음 전체만 보류, 다른 묶음은 진행
    assert "B/L을 찾지 못함" in files["자료/p.png"]["reason"]
    assert files["ok/CI.xlsx"]["status"] == "planned"
    picked = [entry("자료/CI.xlsx", ci("INV-9"), bl=BL3), entry("자료/p.png", PHOTO, bl=BL3)]
    preview, saved = run("A", picked)
    assert by(preview)["자료/p.png"]["targets"][0]["path"] == f"A사/{SD}/{BL3}/p.png"
    assert saved["saved"] == 2


def test_folder_with_two_bls_is_held_with_options(mock_drive):
    pairs = [entry("mix/a.pdf", bl_doc(BL1)), entry("mix/b.pdf", bl_doc(BL2))]
    preview, _ = run("A", pairs, save=False)
    f = by(preview)["mix/a.pdf"]
    assert f["status"] == "need_check" and "후보가 여러 개" in f["reason"]
    assert f["bl_options"] == sorted([BL1, BL2])


def test_registered_invoice_identifies_arbitrary_folder(mock_drive):
    mock_drive.bl_reg = ship.BlRegistry({BL3}, {"INV-7": {BL3}})
    preview, _ = run("A", [entry("3/CI.xlsx", ci("INV-7")), entry("3/p.png", PHOTO)], save=False)
    f = by(preview)["3/p.png"]
    assert f["bl"] == BL3 and f["targets"][0]["path"] == f"A사/{SD}/{BL3}/p.png"
    assert any("등록된 선적 건" in e for e in f["evidence"])


def test_duplicate_existing_candidates_are_not_chosen(mock_drive):
    mock_drive.tree["sa"].append(_d("e2", f"{BL1} (2)"))
    preview, _ = run("A", bl_folder(), save=False)
    f = by(preview)["새 폴더 (2)/CI.xlsx"]
    assert f["status"] == "need_check" and "여러 개라 고르지 않았습니다" in f["reason"]
    # 예전 자리(화주 폴더 바로 아래)와 선적서류 안에 같은 B/L 폴더가 하나씩이어도 고르지 않음
    mock_drive.tree["sa"] = [_d("ea", BL1)]
    mock_drive.tree["a"].append(_d("legacy", f"(AX 연습용) {BL1} M-01 외"))
    preview, _ = run("A", bl_folder(), save=False)
    assert "여러 개라 고르지 않았습니다" in by(preview)["새 폴더 (2)/CI.xlsx"]["reason"]


def test_legacy_folder_at_shipper_root_is_reused_not_moved(mock_drive):
    mock_drive.tree["sa"] = []
    mock_drive.tree["a"].append(_d("legacy", f"(AX 연습용) {BL1} M-01 외"))
    mock_drive.tree["legacy"] = []
    preview, saved = run("A", bl_folder())
    f = by(preview)["새 폴더 (2)/CI.xlsx"]
    assert f["targets"][0]["path"] == f"A사/(AX 연습용) {BL1} M-01 외/CI.xlsx"
    assert "예전 자리" in f["place_note"]
    assert saved["saved"] == 4 and mock_drive.tree["sa"] == []


def test_existing_folder_with_arbitrary_name_found_by_same_content(mock_drive):
    data = pl("INV-1", BL1)
    mock_drive.tree["sa"] = [_d("n3", "3")]
    mock_drive.tree["n3"] = [
        {
            "id": "x",
            "name": "PL.xlsx",
            "mimeType": "x",
            "sha256Checksum": hashlib.sha256(data).hexdigest(),
        }
    ]
    preview, saved = run("A", [entry("새 폴더/PL.xlsx", data), entry("새 폴더/p.png", PHOTO)])
    f = by(preview)["새 폴더/p.png"]
    assert f["targets"][0]["path"] == f"A사/{SD}/3/p.png" and "같은 내용" in f["place_note"]
    assert (saved["saved"], saved["already"]) == (1, 1) and [
        c["name"] for c in mock_drive.tree["sa"]
    ] == ["3"]


def test_same_name_other_content_in_subfolder_not_overwritten(mock_drive):
    mock_drive.tree["ea"].append(_d("eas", "사진"))
    mock_drive.tree["eas"] = [
        {"id": "op", "name": "p1.png", "mimeType": "image/png", "sha256Checksum": "other"}
    ]
    _, saved = run("A", bl_folder())
    f = by(saved)["새 폴더 (2)/사진/p1.png"]
    assert f["status"] == "failed" and "덮어쓰지 않음" in f["reason"]
    assert mock_drive.tree["eas"] == [
        {"id": "op", "name": "p1.png", "mimeType": "image/png", "sha256Checksum": "other"}
    ]
    assert saved["saved"] == 3


def test_partial_failure_then_retry_without_duplicates(mock_drive):
    pairs = bl_folder()  # 같은 내용으로 다시 보낸다(엑셀은 만들 때마다 시각이 들어가 내용이 달라짐)
    mock_drive.fail_names = {"PL.xlsx"}  # 두 번째 파일에서 Drive 오류 → 멈춤, 나머지 미처리
    _, first = run("S9", pairs)
    assert (first["saved"], first["failed"], first["skipped"]) == (1, 1, 2)
    mock_drive.lost_names = {"B-L.pdf"}  # 다시 보낼 때 하나는 올라갔지만 응답을 못 받음
    _, second = run("S9", pairs)
    assert second["failed"] == 1
    _, third = run("S9", pairs)
    assert (third["saved"], third["already"], third["failed"]) == (1, 3, 0)
    _, fourth = run("S9", pairs)
    assert (fourth["saved"], fourth["already"]) == (0, 4)
    ship_id = kids(mock_drive.tree, "c")[SD]["id"]
    assert [c["name"] for c in mock_drive.tree["c"]].count(SD) == 1
    assert [c["name"] for c in mock_drive.tree[ship_id]] == [BL1]
    bl_id = mock_drive.tree[ship_id][0]["id"]
    assert sorted(c["name"] for c in mock_drive.tree[bl_id]) == [
        "B-L.pdf",
        "CI.xlsx",
        "PL.xlsx",
        "사진",
    ]


def test_bl_already_in_done_folder_is_held(mock_drive):
    mock_drive.tree["da"] = [_d("old-done", BL2)]
    preview, _ = run("A", [entry("f/PL.xlsx", pl("INV-2", BL2))], save=False)
    assert "처리완료 폴더에 같은 B/L" in by(preview)["f/PL.xlsx"]["reason"]


def test_two_shipping_dirs_are_not_chosen(mock_drive):
    mock_drive.tree["a"].append(_d("sa2", "선적 서류"))
    preview, _ = run("A", bl_folder(), save=False)
    assert "'선적서류' 폴더가 여러 개" in by(preview)["새 폴더 (2)/CI.xlsx"]["reason"]


def test_preview_key_changes_when_drive_changes(mock_drive):
    pairs = bl_folder()
    items = [{**i, "send": True} for i, _ in pairs]
    preview = refs.plan("S9", items)
    mock_drive.tree["c"].append(
        _d("late", "선적 서류")
    )  # 미리보기 뒤 누가 이름이 조금 다른 선적서류를 만듦 → 경로 바뀜
    mock_drive.tree["late"] = []
    with pytest.raises(AppError) as e:
        refs.plan("S9", items, key=preview["key"], payloads={i["name"]: d for i, d in pairs})
    assert e.value.code == "placement_changed" and mock_drive.tree["late"] == []


def test_archive_moves_only_bls_meeting_done_condition(mock_drive, monkeypatch):
    """[처리완료로 옮기기](a1_history archive_ready 그대로): 그 B/L 행에 '자료 추가 필요' 칸이 하나도 없을 때만 이동.
    dev move_done은 폴더 이름('<B/L> <모델> 외')으로 연결 화주 폴더 바로 아래를 찾는다."""
    mock_drive.tree["a"] += [_d("f1", f"{BL1} M-01 외"), _d("f2", f"{BL2} M-01 외")]
    mock_drive.tree["f1"], mock_drive.tree["f2"] = [], []

    def row(bl, flag):
        return SimpleNamespace(
            shipment_key=bl, model="M-01", is_part=False, cells={"x": SimpleNamespace(flag=flag)}
        )

    monkeypatch.setattr(
        rows_service.work_db, "list_rows", lambda sid: [row(BL1, "ok"), row(BL2, "need_input")]
    )
    monkeypatch.setattr(rows_service.drive, "status", lambda: {"ok": True})
    monkeypatch.setattr(rows_service.drive, "write_status", lambda: {"ok": True})
    monkeypatch.setattr(rows_service.google_auth, "headers", lambda: {"Authorization": "mock"})
    import app.a3_judge.history_sheet.service as sheet

    monkeypatch.setattr(sheet, "sync", lambda sid: {"ok": True})
    out = rows_service.archive_ready("A")
    assert out["ready"] == [BL1] and out["moved"] == [BL1]
    assert [c["name"] for c in mock_drive.tree["da"]] == [f"{BL1} M-01 외"]
    assert f"{BL2} M-01 외" in kids(mock_drive.tree, "a")  # 완료 조건 미충족 B/L은 그대로
    again = rows_service.archive_ready("A")  # 다시 눌러도 두 번 옮기지 않음
    assert again["moved"] == [] and again["already"] == [BL1] and len(mock_drive.patches) == 1


def test_imported_folder_moves_by_id_after_import_and_conflict_is_kept(mock_drive, monkeypatch):
    """dev 동작(12/11 KHS): 드라이브에서 가져오기 처리 직후 sources._move_done이 가져온 폴더(ID)를 처리완료로 옮긴다.
    이것은 '가져오기 처리 성공'일 뿐 검역 업무 전체 완료가 아니다. 이름이 무엇이든 옮기고, 처리완료에 같은 이름이
    있으면 옮기지 않으며(conflict, 덮어쓰기 없음) 경고를 남긴다. 다시 불러도 두 번 옮기지 않는다."""
    monkeypatch.setattr(sources.google_auth, "headers", lambda: {"Authorization": "mock"})
    mock_drive.tree["sa"] += [_d("x1", "아무 이름 폴더"), _d("x2", BL2)]
    mock_drive.tree["x1"], mock_drive.tree["x2"] = [], []
    mock_drive.tree["da"] = [_d("old", BL2)]  # 처리완료에 같은 이름(다른 폴더)

    moved, clash = {"rows": ["r1"]}, {"rows": ["r2"]}
    sources._move_done("A", [("x1", moved), ("x2", clash)])
    assert moved["archived"] == archive.MOVED and "warnings" not in moved
    assert clash["archived"] == archive.CONFLICT and clash["warnings"]
    assert sorted(kids(mock_drive.tree, "da")) == sorted(["아무 이름 폴더", BL2])
    assert [c["id"] for c in mock_drive.tree["da"] if c["name"] == BL2] == ["old"]  # 덮어쓰지 않음
    assert "x2" in [c["id"] for c in mock_drive.tree["sa"]]
    again = {"rows": ["r1"]}
    sources._move_done("A", [("x1", again)])  # 재시도
    assert again["archived"] == archive.ALREADY and len(mock_drive.patches) == 1


def test_parent_folder_with_bl_folder_and_photo_folder_is_one_shipment(mock_drive):
    """고른 폴더에 파일이 바로 없고 '선적서류 하위 폴더 1개 + 사진 하위 폴더'면 사진 폴더는 그 선적 건의 내부 구조(12/11 보완)."""
    pairs = [
        entry("상위/x1/PL.xlsx", pl("INV-1", BL1)),
        entry("상위/자료/p.png", PHOTO),
    ]
    preview, _ = run("A", pairs, save=False)
    files = by(preview)
    assert {f["folder"] for f in files.values()} == {"상위"}
    assert all(f["status"] == "planned" and f["bl"] == BL1 for f in files.values())
    assert files["상위/자료/p.png"]["targets"][0]["path"] == f"A사/{SD}/2026.12 {BL1}/자료/p.png"
    assert files["상위/x1/PL.xlsx"]["targets"][0]["path"] == f"A사/{SD}/2026.12 {BL1}/x1/PL.xlsx"


def test_bundle_roots_pure():
    names = ["t/a/1.pdf", "t/b/2.pdf", "u/1.pdf", "u/s/2.png", "v/c/1.pdf", "v/d/2.png"]
    roots, mixed = refs.bundle_roots(
        names, {"t/a/1.pdf": {BL1}, "t/b/2.pdf": {BL2}, "u/1.pdf": {BL1}, "v/c/1.pdf": {BL1}}
    )
    assert (
        roots["t/a/1.pdf"] == "t/a" and roots["t/b/2.pdf"] == "t/b"
    )  # 하위 폴더마다 다른 B/L → 나눔
    assert roots["u/s/2.png"] == "u"  # 파일이 바로 있으면 고른 폴더 = 선적 건 1개(하위 폴더 그대로)
    assert roots["v/d/2.png"] == "v" and not mixed  # 선적서류 폴더 1개 + 사진 폴더 → 한 건


def test_upload_list_import_rows_then_done_move_connected(mock_drive, monkeypatch):
    """연결(팀 결정 12/11, PR #89): ① [사본 저장] → 화주/선적서류/B/L 폴더 ② 드라이브에서 가져오기(a0_reader) 목록에
    그 폴더가 보이고 ③ 가져오면 행이 생긴 뒤 ④ 그 폴더(ID)가 화주/처리완료로 옮겨진다(dev 동작: 가져오기 처리 성공 직후 —
    검역 업무 전체 완료가 아님). 저장만으로는 옮기지 않는다. 다시 가져와도 두 번 옮기지 않는다.
    모의 Drive + 임시 DB(A4 conftest)만. AI·Supabase·유니패스 실제 연결 없음."""
    from app.core.config import get_settings

    monkeypatch.setenv("LLM_ENABLED", "false")
    monkeypatch.setenv("UNIPASS_MODE", "mock")
    monkeypatch.setenv("SUPABASE_URL", "")
    get_settings.cache_clear()
    root = SHIPPERS["B"][0]
    monkeypatch.setattr(folders, "folder_id_for", lambda sid, *a: root)
    monkeypatch.setattr(drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(drive.google_auth, "headers", lambda: {"Authorization": "mock"})
    monkeypatch.setattr(sources.google_auth, "headers", lambda: {"Authorization": "mock"})
    pairs = bl_folder("B-L 폴더")
    content = {i["name"].rsplit("/", 1)[-1]: d for i, d in pairs}
    monkeypatch.setattr(drive, "download_doc", lambda f: (f["name"], content[f["name"]]))

    # ① 사본 저장: B사/선적 서류/<B/L> (처리완료로 옮기지 않음)
    _, saved = run("B", pairs)
    assert saved["saved"] == 4 and saved["failed"] == 0
    bl_id = kids(mock_drive.tree, "sb")[BL1]["id"]
    assert mock_drive.tree["db"] == [] and mock_drive.patches == []

    # ② 드라이브에서 가져오기 목록: 화주 '선적서류' 안 B/L 폴더가 선적 1건
    listed = sources.drive_shipments("B")
    keys = [s["key"] for s in listed["shipments"]]
    assert bl_id in keys

    # ③ 가져오기 → 행 생성 → ④ 처리완료 이동(폴더째)
    (got,) = sources.drive_import("B", [bl_id])["results"]
    assert got["status"] == "imported" and got["rows"] > 0 and got["bl_no"] == BL1
    assert got["archived"] == archive.MOVED
    assert BL1 in kids(mock_drive.tree, "db") and BL1 not in kids(mock_drive.tree, "sb")
    assert "사진" in kids(mock_drive.tree, bl_id)  # 하위 폴더도 그대로 함께
    assert len(mock_drive.patches) == 1

    # 재시도: 처리완료 안에 있는 폴더를 다시 가져와도 옮기지 않음(화주 선적서류 밖이라 이동 대상 아님)
    (again,) = sources.drive_import("B", [bl_id])["results"]
    assert again["status"] == "skipped" and "archived" not in again
    assert len(mock_drive.patches) == 1 and BL1 in kids(mock_drive.tree, "db")


# ── 상위 폴더 안 B/L 하위 폴더 2개(12/11 실제 구조 재현, 가상 서류) ─────────────────────
# 상위 '<B/L1> <모델>' 폴더 안에 '<B/L2> <모델> 외'와 '<B/L1> <모델>' 하위 폴더, 각 CI·PL 엑셀(B/L·인보이스 칸 없음) +
# 원산지증명서 PDF + 제목 없는 B/L PDF(본문에 그 B/L 번호만 적힘). 실제 서류에서 B/L 칸·제목을 못 읽던 모양 그대로.
def _ci_pl_no_numbers() -> bytes:
    wb = Workbook()
    for title in ("COMMERCIAL INVOICE", "PACKING LIST"):
        ws = wb.create_sheet(title.split()[-1])
        ws.append([title])
        ws.append(["Model", "Description", "Qty", "Amount"])
        ws.append(["M-01", "RICE COOKER", 10, 100])
    del wb["Sheet"]
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _untitled_bl(number: str | None) -> bytes:
    lines = ["SHIPPER: VIRTUAL TRADING", "CONSIGNEE: TO ORDER"]
    return pdf(*lines, f"No. {number}") if number else pdf(*lines)


def _two_bl_parent(with_numbers: bool = True) -> list[tuple[dict, bytes]]:
    top = f"{BL1} M-01"
    out = []
    for sub, bl in ((f"{BL2} M-02 외", BL2), (f"{BL1} M-01", BL1)):
        out += [
            entry(f"{top}/{sub}/CI PL.xls", _ci_pl_no_numbers()),
            entry(f"{top}/{sub}/CO.pdf", pdf("CERTIFICATE OF ORIGIN", "Exporter: VIRTUAL TRADING")),
            entry(f"{top}/{sub}/BL.pdf", _untitled_bl(bl if with_numbers else None)),
        ]
    return out


def test_parent_with_two_bl_subfolders_splits_and_reads_bl_from_content(mock_drive):
    """하위 폴더마다 묶음. B/L은 B/L PDF 본문에 적힌 번호(폴더 이름의 번호와 같음)로 정하고, 서로 다른 B/L을 합치지 않는다."""
    pairs = _two_bl_parent()
    preview, saved = run("A", pairs)
    files = by(preview)
    top = f"{BL1} M-01"
    assert {f["folder"] for f in files.values()} == {f"{top}/{BL2} M-02 외", f"{top}/{BL1} M-01"}
    for n, f in files.items():
        want = BL2 if f"/{BL2} " in n else BL1
        assert f["status"] == "planned" and f["bl"] == want, (n, f["reason"])
        # 새 B/L 폴더는 고른 하위 폴더 이름 그대로, 같은 B/L 폴더가 이미 있으면(A사 '2026.12 <B/L1>') 그 폴더 재사용
        dest = f"2026.12 {BL1}" if want == BL1 else f"{BL2} M-02 외"
        assert f["targets"][0]["path"] == f"A사/{SD}/{dest}/{n.rsplit('/', 1)[-1]}"
        assert any("폴더 이름의 번호와 같음" in e for e in f["evidence"])
    assert saved["saved"] == 6 and saved["failed"] == 0
    sa = kids(mock_drive.tree, "sa")
    assert set(kids(mock_drive.tree, sa[f"{BL2} M-02 외"]["id"])) == {
        "CI PL.xls",
        "CO.pdf",
        "BL.pdf",
    }
    assert {"CI PL.xls", "CO.pdf", "BL.pdf"} <= set(
        kids(mock_drive.tree, sa[f"2026.12 {BL1}"]["id"])
    )


def test_parent_with_unreadable_bls_holds_each_subfolder_separately(mock_drive):
    """번호를 못 읽으면 상위 폴더 전체가 아니라 하위 묶음마다 보류하고, 묶음마다 따로 지정한다. 이름만으로 정하지 않는다."""
    pairs = _two_bl_parent(with_numbers=False)
    preview, _ = run("A", pairs, save=False)
    files = by(preview)
    top = f"{BL1} M-01"
    a, b = f"{top}/{BL2} M-02 외", f"{top}/{BL1} M-01"
    assert {f["folder"] for f in files.values()} == {a, b}  # 상위 폴더 하나로 합치지 않음
    assert all(f["status"] == "need_check" and not f["bl"] for f in files.values())
    assert f"폴더 이름에는 {BL2} - 이름만으로 정하지 않음" in files[f"{a}/BL.pdf"]["reason"]
    # 한 묶음만 지정 → 그 묶음만 진행, 다른 묶음은 계속 보류
    picked = [(dict(i, bl=BL2) if i["name"].startswith(a + "/") else i, d) for i, d in pairs]
    preview, saved = run("A", picked)
    files = by(preview)
    assert all(
        f["status"] == "planned" and f["bl"] == BL2
        for n, f in files.items()
        if n.startswith(a + "/")
    )
    assert all(f["status"] == "need_check" for n, f in files.items() if n.startswith(b + "/"))
    assert saved["saved"] == 3 and list(
        kids(mock_drive.tree, kids(mock_drive.tree, "sa")[f"{BL2} M-02 외"]["id"])
    )


def test_bundle_roots_splits_by_shipping_docs_without_bl():
    names = [
        "p/x/ci.xls",
        "p/x/bl.pdf",
        "p/y/ci.xls",
        "q/x/ci.xls",
        "q/y/p.png",
        "r/x/ci.xls",
        "r/y/ci.xls",
    ]
    docs = {"p/x/ci.xls", "p/y/ci.xls", "q/x/ci.xls", "r/x/ci.xls", "r/y/ci.xls"}
    bl_of = {"r/x/ci.xls": {BL1}, "r/y/ci.xls": {BL1}}
    roots, mixed = refs.bundle_roots(names, bl_of, docs)
    assert (
        roots["p/x/bl.pdf"] == "p/x" and roots["p/y/ci.xls"] == "p/y"
    )  # B/L 못 읽어도 선적서류 폴더 2개 → 나눔
    assert (
        roots["q/y/p.png"] == "q" and "q" not in mixed
    )  # 선적서류 폴더 1개 + 사진 폴더 → 한 건(근거 없어 mixed 아님)
    assert roots["r/y/ci.xls"] == "r"  # 둘 다 같은 B/L 하나로 읽힘 → 한 건


# ── 12/11 보완: 제목·양식에 기대지 않는 번호 읽기 + 여러 선적 폴더 나누기 ──
INV_A, INV_B = "JHR20261201", "IHE20261202"
CNTR = "CSQU3054383"  # ISO 6346 확인 숫자가 맞는 컨테이너 번호(가상)


def _book(*sheets: tuple[str, list[list[object]]]) -> bytes:
    """시트 여러 개 엑셀. sheets = (시트 이름, 줄들)."""
    wb = Workbook()
    del wb["Sheet"]
    for title, rows in sheets:
        ws = wb.create_sheet(title)
        for r in rows:
            ws.append(r)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _scan_pdf(tag: str) -> bytes:
    """글자 없는 PDF(스캔본 모양). 같은 바이트가 다른 테스트 캐시와 겹치지 않게 꼬리표를 붙인다."""
    return pdf() + f"\n% {tag}".encode()


def _paths(f: dict) -> list[str]:
    return [t["path"] for t in f["targets"]]


def test_untitled_docs_other_layouts_and_multi_sheet_read_bl(mock_drive):
    """제목('BILL OF LADING') 없는 B/L·다른 양식·여러 시트: 표기 뒤 다음 줄·띄어 쓴 번호, 다른 시트 한글 표기 옆 칸,
    'No. & Date of Invoice' 아래 칸 인보이스 번호. 하위 폴더마다 나누고 B/L마다 따로 저장한다."""
    pairs = [
        entry(
            "묶음/s1/BL.pdf",
            pdf(
                "SHIPPER: VIRTUAL TRADING",
                "CONSIGNEE: TO ORDER",
                "B / L   Number :",
                "FGLGZ 2611010",
            ),
        ),
        entry("묶음/s1/CI.xlsx", ci(INV_A)),
        entry(
            "묶음/s2/docs.xlsx",
            _book(
                (
                    "CI",
                    [["COMMERCIAL INVOICE"], ["No. & Date of Invoice:"], [f"{INV_B}  2026.12.02"]],
                ),
                ("PL", [["PACKING LIST"], ["Shipper", "X"], ["선하증권 번호", None, BL2]]),
            ),
        ),
        entry("묶음/s2/HBL.pdf", pdf("SEA WAYBILL", f"HBL NO.: {BL2}")),
    ]
    preview, saved = run("A", pairs)
    files = by(preview)
    assert {f["folder"] for f in files.values()} == {"묶음/s1", "묶음/s2"}
    for n, f in files.items():
        want = BL1 if n.startswith("묶음/s1/") else BL2
        assert f["status"] == "planned" and f["bl"] == want, (n, f["reason"])
    assert any("다음 줄" in e for e in files["묶음/s1/BL.pdf"]["evidence"])
    assert any("B/L 번호 표기" in e for e in files["묶음/s2/docs.xlsx"]["evidence"])
    assert _paths(files["묶음/s1/CI.xlsx"]) == [
        f"A사/{SD}/2026.12 {BL1}/CI.xlsx"
    ]  # 같은 B/L 폴더 재사용
    assert _paths(files["묶음/s2/docs.xlsx"]) == [f"A사/{SD}/{BL2}/docs.xlsx"]  # 새 B/L 폴더
    assert saved["saved"] == 4 and saved["failed"] == 0


def test_scanned_bl_read_by_local_ocr(mock_drive, monkeypatch):
    """스캔 B/L: 기존 OCR 경로(PC 안)로 읽은 글자에서 표기 뒤 번호. 근거에 OCR 확인 필요를 남긴다."""
    monkeypatch.setattr(
        ship,
        "_ocr",
        lambda path: ["SEA WAYBILL", "SHIPPER: VIRTUAL TRADING", "B / L No.", "SHAZ 26110042"],
    )
    pairs = [
        entry("스캔건/scan 001.pdf", _scan_pdf("ocr-bl")),
        entry("스캔건/CI.xlsx", ci("INV-31")),
    ]
    preview, _ = run("A", pairs, save=False)
    files = by(preview)
    assert all(f["status"] == "planned" and f["bl"] == BL2 for f in files.values()), files
    ev = " ".join(files["스캔건/scan 001.pdf"]["evidence"])
    assert "OCR" in ev and "B/L 번호" in ev


def test_number_conflicts_hold_only_that_bundle(mock_drive):
    """번호 충돌: 폴더 이름(BL2) ↔ 내용(BL1)이면 그 묶음만 보류. 폴더 이름의 번호가 인보이스 번호·컨테이너 번호·모델명이면
    B/L로 쓰지 않는다. 정상 묶음(본문에 폴더 이름의 B/L만 적힌 제목 없는 B/L)은 막히지 않고 저장된다."""
    top = "상위"
    good = f"{top}/{BL3} CAF-E0820TB"
    pairs = [
        # ① 폴더 이름 BL2, 내용 표기 BL1 → 충돌
        entry(f"{top}/{BL2} M-02/BL.pdf", pdf("SHIPPER: X", f"B/L No: {BL1}")),
        entry(f"{top}/{BL2} M-02/CI.xlsx", ci("INV-41")),
        # ② 폴더 이름의 번호 = 인보이스 번호(B/L 본문에도 적힘) → B/L 아님
        entry(f"{top}/{INV_A} M-03/CI.xlsx", ci(INV_A)),
        entry(f"{top}/{INV_A} M-03/BL.pdf", pdf("SHIPPER: X", f"INVOICE: {INV_A}")),
        # ③ 폴더 이름의 번호 = 컨테이너 번호 → B/L 아님
        entry(f"{top}/{CNTR} M-04/CI.xlsx", ci("INV-43")),
        entry(f"{top}/{CNTR} M-04/BL.pdf", pdf("SHIPPER: X", f"CONTAINER {CNTR}")),
        # ④ 정상: 제목·표기 없는 B/L 본문에 폴더 이름의 B/L, 모델 코드(CAF-E0820TB)는 CI 품목 줄·B/L 품명에 같이 적힘
        entry(f"{good}/CI.xlsx", xlsx_ci_with_model("INV-44", "CAF-E0820TB")),
        entry(f"{good}/BL.pdf", pdf("SHIPPER: X", f"No. {BL3}", "RICE COOKER CAF-E0820TB")),
    ]
    preview, saved = run("A", pairs)
    files = by(preview)
    folders_seen = {f["folder"] for f in files.values()}
    assert len(folders_seen) == 4  # 상위 폴더 하나로 합치지 않음
    c1 = files[f"{top}/{BL2} M-02/BL.pdf"]
    assert c1["status"] == "need_check" and "B/L 근거가 서로 다름" in c1["reason"]
    assert set(c1["bl_options"]) == {BL1, BL2}
    for k, num, why in (
        (f"{top}/{INV_A} M-03/BL.pdf", INV_A, "인보이스"),
        (f"{top}/{CNTR} M-04/BL.pdf", CNTR, "컨테이너 번호"),
    ):
        f = files[k]
        assert f["status"] == "need_check" and not f["bl"], f["reason"]
        assert num not in f["bl_options"] and why in f["reason"], f["reason"]
    for n in (f"{good}/CI.xlsx", f"{good}/BL.pdf"):
        assert files[n]["status"] == "planned" and files[n]["bl"] == BL3, files[n]["reason"]
    assert "CAFE0820TB" not in files[f"{good}/BL.pdf"]["bl_options"]
    assert saved["saved"] == 2 and saved["failed"] == 0


def xlsx_ci_with_model(invoice: str, model: str) -> bytes:
    return _book(
        (
            "CI",
            [
                ["COMMERCIAL INVOICE"],
                ["Invoice No", invoice],
                ["Model", "Description", "Qty", "Amount"],
                [model, "RICE COOKER", 10, 100],
            ],
        )
    )


def test_nested_shipping_folder_photo_inside_and_unread_bundle_does_not_block(mock_drive):
    """'자료/선적서류/{a, b, c}'를 통째로 고름: 깊이와 상관없이 선적 폴더마다 나눈다. a의 사진 폴더는 a 안 구조 그대로,
    내용을 읽지 못한 c는 따로 보류되고 a·b는 그대로 진행·저장된다."""
    root = "자료/선적서류"
    pairs = [
        entry(f"{root}/a/PL.xlsx", pl("INV-51", BL1)),
        entry(f"{root}/a/사진/p1.png", PHOTO),
        entry(f"{root}/b/PL.xlsx", pl("INV-52", BL2)),
        ({"name": f"{root}/c/scan.pdf", "sha256": "f" * 64}, b"unread"),  # 내용 확인 결과 없음
    ]
    preview, saved = run("A", pairs)
    files = by(preview)
    assert files[f"{root}/a/사진/p1.png"]["folder"] == f"{root}/a"
    assert _paths(files[f"{root}/a/사진/p1.png"]) == [f"A사/{SD}/2026.12 {BL1}/사진/p1.png"]
    assert (
        files[f"{root}/b/PL.xlsx"]["folder"] == f"{root}/b"
        and files[f"{root}/b/PL.xlsx"]["bl"] == BL2
    )
    c = files[f"{root}/c/scan.pdf"]
    assert c["folder"] == f"{root}/c" and c["status"] == "need_check"
    assert all(f["status"] == "planned" for n, f in files.items() if not n.startswith(f"{root}/c/"))
    assert saved["saved"] == 3 and saved["failed"] == 0


def test_bundle_roots_nested_unread_and_attach():
    names = [
        "t/선적서류/a/ci.xls",
        "t/선적서류/b/ci.xls",
        "u/서류/ci.xls",
        "u/사진/p.png",
        "w/a/ci.xls",
        "w/b/scan.pdf",
        "w/사진/p.png",
        "x/서류/1/ci.xls",
        "x/서류/2/ci.xls",
        "x/사진/p.png",
    ]
    docs = {n for n in names if n.endswith("ci.xls")}
    roots, mixed = refs.bundle_roots(names, {}, docs, {"w/b/scan.pdf"})
    assert (
        roots["t/선적서류/a/ci.xls"] == "t/선적서류/a"
        and roots["t/선적서류/b/ci.xls"] == "t/선적서류/b"
    )
    assert roots["u/사진/p.png"] == "u"  # 선적서류 폴더 1개 + 사진 → 한 건
    assert roots["w/a/ci.xls"] == "w/a" and roots["w/b/scan.pdf"] == "w/b"  # 판독 못 한 폴더는 따로
    assert roots["w/사진/p.png"] == "w/사진"  # 여러 건 사이 사진 폴더는 어느 건인지 몰라 따로(지정)
    assert roots["x/서류/1/ci.xls"] == "x/서류/1" and roots["x/사진/p.png"] == "x/사진"
    assert not mixed
