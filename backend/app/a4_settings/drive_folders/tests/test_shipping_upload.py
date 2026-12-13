"""'자료 폴더 정리' 선적서류 함께 올리기(12/10, 12/11 경로) — 모의 Drive(메모리 트리, 실제 Drive 쓰기 없음).
낱개 파일: 단일 파일 · 여러 B/L · 참고자료와 섞기 · 분류 실패(B/L 없음·여러 후보·종류 다름·처리완료·폴더 겹침) · 동명 충돌 · 재시도.
새 B/L 폴더는 화주 폴더 / 선적서류 안(12/11). 예전 자리(화주 폴더 바로 아래)의 같은 B/L 폴더는 그대로 재사용.
폴더 선택·처리완료 이동·접수 조회는 test_shipping_folders."""

from io import BytesIO

import pytest
from openpyxl import Workbook

from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.drive_folders import shipping_upload as ship
from app.a4_settings.drive_folders.tests.test_reference_upload import (  # noqa: F401 (fixture)
    R1,
    decl,
    local_drive,
)
from app.core.errors import AppError
from app.core.storage import drive

BL1, BL2, BL3 = "FGLGZ2611010", "SHAZ26110042", "NBOX26100040"
DOCS = refs.MODEL_DOCS_DIR
SD = ship.SHIP_DIR


def xlsx(title: str, rows: list[list[object]], sheet: str = "Sheet1") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet
    ws.append([title])
    for r in rows:
        ws.append(r)
    ws.append(["Model", "Description", "Qty", "Amount"])
    ws.append(["M-01", "RICE COOKER", 10, 100])
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def pdf(*lines: str) -> bytes:
    """글자 PDF(Helvetica) 한 쪽 — pdfplumber가 읽는 최소 구조."""
    body = "BT /F1 12 Tf 50 750 Td 14 TL " + " ".join(
        f"({ln.replace('(', '[').replace(')', ']')}) Tj T*" for ln in lines
    )
    stream = f"{body} ET".encode()
    objs = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R"
        b" /Resources << /Font << /F1 5 0 R >> >> >>",
        b"<< /Length " + str(len(stream)).encode() + b" >>\nstream\n" + stream + b"\nendstream",
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{off:010d} 00000 n \n".encode() for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF".encode()
    return bytes(out)


def bl_doc(bl: str) -> bytes:
    return pdf("BILL OF LADING", f"B/L No: {bl}", "Vessel: SAWASDEE ATLANTIC")


def ci(invoice: str, *extra: list[object]) -> bytes:
    return xlsx("COMMERCIAL INVOICE", [["Invoice No", invoice], *extra])


def pl(invoice: str, bl: str = "") -> bytes:
    rows: list[list[object]] = [["Invoice No", invoice]]
    if bl:
        rows.append(["B/L No", bl])
    return xlsx("PACKING LIST", rows)


@pytest.fixture
def ships(local_drive, monkeypatch):  # noqa: F811
    local_drive.bl_reg = ship.BlRegistry()
    monkeypatch.setattr(refs, "_bl_registry", lambda sid: local_drive.bl_reg)
    return local_drive


def entry(name: str, data: bytes, **pick) -> tuple[dict, bytes]:
    """화면과 같은 순서: JSON은 글자, 그 밖은 내용 확인(/inspect) 결과 sha256를 붙인다."""
    got = {"name": name, **pick}
    if name.endswith(".json"):
        got["text"] = data.decode()
    else:
        got["sha256"] = ship.inspect_bytes(name, data)["sha256"]
    return got, data


def run(pairs: list[tuple[dict, bytes]], *, save: bool = True) -> tuple[dict, dict | None]:
    items = [i for i, _ in pairs]
    first = refs.classify_only("C-test", items)
    ok = {f["name"] for f in first["files"] if f["status"] != "need_check"}
    items = [{**i, "send": i["name"] in ok} for i in items]
    preview = refs.plan("C-test", items)
    if not save:
        return preview, None
    saved = refs.plan(
        "C-test",
        [{k: v for k, v in i.items() if not (k == "text" and i["send"])} for i in items],
        key=preview["key"],
        payloads={i["name"]: d for i, d in pairs if i["name"] in ok},
    )
    return preview, saved


def by_name(out: dict) -> dict[str, dict]:
    return {f["name"]: f for f in out["files"]}


def folder(tree: dict, parent: str, name: str) -> dict | None:
    hits = [c for c in tree[parent] if c["name"] == name]
    assert len(hits) <= 1, f"{name} 중복"
    return hits[0] if hits else None


def ship_id(tree: dict, root: str = "c") -> str:
    """화주 폴더 안 선적서류 폴더 ID(하나여야 함)."""
    hits = [c["id"] for c in tree[root] if c["name"] == SD]
    assert len(hits) == 1, hits
    return hits[0]


def names_in(tree: dict, parent: str, name: str) -> list[str]:
    f = folder(tree, parent, name)
    return sorted(c["name"] for c in tree[f["id"]]) if f else []


def test_single_bl_file_goes_to_new_bl_folder_in_shipping_dir(ships):
    preview, saved = run([entry("scan01.pdf", bl_doc(BL1))])
    f = by_name(preview)["scan01.pdf"]
    assert f["group"] == "shipping" and f["kind"] == "선적서류 B/L" and f["bl"] == BL1
    assert [t["path"] for t in f["targets"]] == [f"C사/{SD}/{BL1}/scan01.pdf"]
    assert f["targets"][0]["new_folder"] is True
    assert any("내용 B/L 번호 칸" in e for e in f["evidence"])
    assert (saved["saved"], saved["already"], saved["failed"]) == (1, 0, 0)
    assert names_in(ships.tree, ship_id(ships.tree), BL1) == ["scan01.pdf"]


def test_type_comes_from_content_not_file_name(ships):
    # 이름에 종류 표시가 없어도 내용(제목)으로 CI·PL을 알아본다
    preview, _ = run([entry("a.xlsx", ci("INV-1")), entry("b.xlsx", pl("INV-1", BL1))], save=False)
    got = by_name(preview)
    assert got["a.xlsx"]["kind"] == "선적서류 인보이스(CI)"
    assert got["b.xlsx"]["kind"] == "선적서류 패킹리스트(PL)"
    # CI에는 B/L이 없지만 같이 고른 PL과 인보이스 번호가 같아 그 B/L
    assert got["a.xlsx"]["bl"] == BL1
    assert any("인보이스 번호 같음" in e for e in got["a.xlsx"]["evidence"])


def test_many_bls_and_reference_files_sorted_per_file(ships):
    ships.tree["c"].append({"id": "old2", "name": f"2026.11 {BL2}", "mimeType": drive.FOLDER_MIME})
    ships.tree["old2"] = []
    pairs = [
        entry("bl1.pdf", bl_doc(BL1)),
        entry("ci1.xlsx", ci("INV-1")),
        entry("pl1.xlsx", pl("INV-1", BL1)),
        entry("bl2.pdf", bl_doc(BL2)),
        entry("ci2.xlsx", ci("INV-2", ["Remark", f"B/L {BL2}"])),  # 본문에 B/L 번호
        entry(f"{R1} 수입신고서.json", __import__("json").dumps(decl(R1, "M-01")).encode()),
        entry("M-01.xlsx", b"not a real workbook"),  # 참고자료 엑셀(내용이 선적서류 아님)
    ]
    preview, saved = run(pairs)
    got = by_name(preview)
    paths = {n: [t["path"] for t in f["targets"]] for n, f in got.items()}
    assert paths["bl1.pdf"] == [f"C사/{SD}/{BL1}/bl1.pdf"]
    assert paths["ci1.xlsx"] == [f"C사/{SD}/{BL1}/ci1.xlsx"]
    assert paths["pl1.xlsx"] == [f"C사/{SD}/{BL1}/pl1.xlsx"]
    # 같은 B/L 폴더(이름에 날짜가 붙어 있어도)는 재사용 — 예전 자리(화주 폴더 바로 아래) 과거 자료도 그대로
    assert paths["bl2.pdf"] == [f"C사/2026.11 {BL2}/bl2.pdf"]
    assert paths["ci2.xlsx"] == [f"C사/2026.11 {BL2}/ci2.xlsx"]
    assert got["bl2.pdf"]["targets"][0]["new_folder"] is False
    assert paths[f"{R1} 수입신고서.json"] == [f"C사/{DOCS}/M-01/{R1} 수입신고서.json"]
    assert paths["M-01.xlsx"] == [f"C사/{DOCS}/M-01/M-01.xlsx"]
    assert got["M-01.xlsx"]["group"] == "reference"
    assert saved["saved"] == 7 and saved["failed"] == 0
    assert names_in(ships.tree, ship_id(ships.tree), BL1) == ["bl1.pdf", "ci1.xlsx", "pl1.xlsx"]
    assert sorted(c["name"] for c in ships.tree["old2"]) == ["bl2.pdf", "ci2.xlsx"]
    # 새 B/L 폴더는 선적서류 안(BL1뿐), 예전 자리의 BL2 폴더는 옮기지 않음
    assert [c["name"] for c in ships.tree["c"] if BL2 in c["name"]] == [f"2026.11 {BL2}"]


def test_unknown_bl_is_held_until_picked(ships):
    preview, _ = run([entry("ci9.xlsx", ci("INV-9"))], save=False)
    f = by_name(preview)["ci9.xlsx"]
    assert f["status"] == "need_check" and "B/L을 찾지 못함" in f["reason"] and not f["targets"]
    preview, saved = run([entry("ci9.xlsx", ci("INV-9"), bl=BL3)])
    f = by_name(preview)["ci9.xlsx"]
    assert f["status"] == "planned" and f["bl"] == BL3
    assert any("담당자 지정" in e for e in f["evidence"])
    assert saved["saved"] == 1 and names_in(ships.tree, ship_id(ships.tree), BL3) == ["ci9.xlsx"]


def test_registered_invoice_gives_bl(ships):
    ships.bl_reg = ship.BlRegistry({BL3}, {"INV-7": {BL3}})
    preview, _ = run([entry("ci7.xlsx", ci("INV-7"))], save=False)
    f = by_name(preview)["ci7.xlsx"]
    assert f["bl"] == BL3 and any("등록된 선적 건" in e for e in f["evidence"])


def test_two_candidates_held_and_pick_must_match_content(ships):
    data = ci("INV-5", ["Remark", f"{BL1} / {BL2}"])
    others = [entry("bl1.pdf", bl_doc(BL1)), entry("bl2.pdf", bl_doc(BL2))]
    preview, _ = run([entry("ci5.xlsx", data), *others], save=False)
    f = by_name(preview)["ci5.xlsx"]
    assert f["status"] == "need_check" and "후보가 여러 개" in f["reason"]
    assert f["bl_options"] == sorted([BL1, BL2])
    # 내용 근거에 없는 B/L은 받지 않는다
    preview, _ = run([entry("ci5.xlsx", data, bl=BL3), *others], save=False)
    assert "내용 근거" in by_name(preview)["ci5.xlsx"]["reason"]
    preview, _ = run([entry("ci5.xlsx", data, bl=BL2), *others], save=False)
    assert by_name(preview)["ci5.xlsx"]["targets"][0]["path"] == f"C사/{SD}/{BL2}/ci5.xlsx"


def test_file_name_alone_does_not_decide_type_or_bl(ships):
    # 이름은 B/L인데 내용 제목이 없으면 보류(이름만으로 정하지 않음)
    preview, _ = run([entry(f"BL_{BL1}.pdf", pdf("hello", "world"))], save=False)
    f = by_name(preview)[f"BL_{BL1}.pdf"]
    assert f["status"] == "need_check" and "파일 이름만으로 정하지 않습니다" in f["reason"]
    # 이름은 B/L, 내용은 인보이스 → 종류 다름
    preview, _ = run([entry("BL_x.xlsx", ci("INV-1"))], save=False)
    assert "서류 종류가 다름" in by_name(preview)["BL_x.xlsx"]["reason"]
    # 이름의 B/L과 내용의 B/L이 다르면 보류
    preview, _ = run([entry(f"{BL2}.pdf", bl_doc(BL1))], save=False)
    f = by_name(preview)[f"{BL2}.pdf"]
    assert "B/L 근거가 서로 다름" in f["reason"] and f["bl_options"] == sorted([BL1, BL2])


def test_bl_only_in_done_folder_or_twice_is_held(ships):
    ships.tree["c"].append({"id": "done", "name": "처리완료", "mimeType": drive.FOLDER_MIME})
    ships.tree["done"] = [{"id": "d1", "name": BL1, "mimeType": drive.FOLDER_MIME}]
    ships.tree["d1"] = []
    preview, _ = run([entry("bl1.pdf", bl_doc(BL1))], save=False)
    assert "처리완료 폴더에 같은 B/L" in by_name(preview)["bl1.pdf"]["reason"]
    ships.tree["c"] += [
        {"id": "x1", "name": BL2, "mimeType": drive.FOLDER_MIME},
        {"id": "x2", "name": f"{BL2} (2)", "mimeType": drive.FOLDER_MIME},
    ]
    preview, _ = run([entry("bl2.pdf", bl_doc(BL2))], save=False)
    assert "여러 개라 고르지 않았습니다" in by_name(preview)["bl2.pdf"]["reason"]


def test_same_name_other_content_is_not_overwritten(ships):
    ships.tree["c"].append({"id": "b1", "name": BL1, "mimeType": drive.FOLDER_MIME})
    ships.tree["b1"] = [
        {"id": "old", "name": "bl1.pdf", "mimeType": "application/pdf", "sha256Checksum": "x"}
    ]
    _, saved = run([entry("bl1.pdf", bl_doc(BL1))])
    f = by_name(saved)["bl1.pdf"]
    assert f["status"] == "failed" and "덮어쓰지 않음" in f["reason"]
    assert ships.tree["b1"] == [
        {"id": "old", "name": "bl1.pdf", "mimeType": "application/pdf", "sha256Checksum": "x"}
    ]


def test_retry_after_lost_response_does_not_duplicate(ships):
    ships.fail_first_copy = True  # 올라갔지만 응답을 못 받음
    pairs = [entry("bl1.pdf", bl_doc(BL1)), entry("ci1.xlsx", ci("INV-1", ["B/L No", BL1]))]
    _, first = run(pairs)
    assert first["failed"] == 1 and first["skipped"] == 1
    _, again = run(pairs)
    assert (again["saved"], again["already"], again["failed"]) == (1, 1, 0)
    _, third = run(pairs)
    assert (third["saved"], third["already"]) == (0, 2)
    assert [c["name"] for c in ships.tree["c"] if c["name"] == SD] == [SD]
    assert [c["name"] for c in ships.tree[ship_id(ships.tree)]] == [BL1]
    assert names_in(ships.tree, ship_id(ships.tree), BL1) == ["bl1.pdf", "ci1.xlsx"]


def test_nothing_goes_to_result_or_done_folders(ships):
    for fid, name in (("res", "결과물"), ("done", "처리완료")):
        ships.tree["c"].append({"id": fid, "name": name, "mimeType": drive.FOLDER_MIME})
        ships.tree[fid] = []
    run([entry("bl1.pdf", bl_doc(BL1)), entry("ci1.xlsx", ci("INV-1", ["B/L No", BL1]))])
    assert ships.tree["res"] == [] and ships.tree["done"] == []
    assert names_in(ships.tree, ship_id(ships.tree), BL1) == ["bl1.pdf", "ci1.xlsx"]
    assert [c["name"] for c in ships.tree["c"] if c["name"] not in ("결과물", "처리완료")] == [SD]


def test_save_rechecks_content(ships):
    # 내용 확인 없이(옛 화면) 미리보기한 CI 엑셀은 참고자료로 보였더라도, 저장 때 받은 내용으로 다시 보면 선적서류 → 저장 안 함
    items = [{"name": "M-02.xlsx", "send": True}]
    preview = refs.plan("C-test", items)
    assert by_name(preview)["M-02.xlsx"]["group"] == "reference"
    with pytest.raises(AppError) as e:
        refs.plan(
            "C-test",
            items,
            key=preview["key"],
            payloads={"M-02.xlsx": ci("INV-1", ["B/L No", BL1])},
        )
    assert e.value.code == "placement_changed"
    assert all(c["name"] not in (BL1, SD) for c in ships.tree["c"])


def test_shipping_only_batch_needs_no_folder_basis(ships):
    ships.basis = None
    preview, _ = run([entry("bl1.pdf", bl_doc(BL1))], save=False)
    assert by_name(preview)["bl1.pdf"]["status"] == "planned"
    with pytest.raises(AppError):
        refs.classify_only("C-test", [{"name": "M-01.xlsx"}])
