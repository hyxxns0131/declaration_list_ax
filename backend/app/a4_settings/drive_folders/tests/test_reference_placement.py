"""'자료 폴더 정리' 배치 위치 판단(12/11 보완) — 모의 Drive(메모리 트리, 실제 Drive 쓰기 없음). 가상 모델·실적번호만.

- [폴더 선택]으로 고른 폴더를 무조건 선적서류로 보지 않는다: 제품 폴더(제품 엑셀·수입신고서·정밀실적/시험성적서 — 실제 사례와
  같은 구조를 가상 코드로 재현) → 현품사진 및 한글표시 사항 / {모델} / 내부 구조 그대로.
- 선적 폴더는 그대로 선적서류, 혼합 폴더는 파일마다 나누고 근거가 섞이거나 없는 파일만 확인 필요.
- 배치 위치 직접 지정(파일·묶음): 필수 정보·다른 화주·동명 충돌 검사는 그대로, 내용과 반대면 재확인 전에는 받지 않음.
- 결과물·처리완료에는 새로 두지 않음, 재시도해도 중복 없음."""

from json import dumps

import pytest

from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.drive_folders import shipping_upload as ship
from app.a4_settings.drive_folders.tests.test_reference_upload import decl, report
from app.a4_settings.drive_folders.tests.test_shipping_folders import (  # noqa: F401 — 픽스처
    PHOTO,
    SD,
    _d,
    by,
    entry,
    kids,
    mock_drive,
    run,
)
from app.a4_settings.drive_folders.tests.test_shipping_upload import BL1, bl_doc, ci, pdf, pl, xlsx

DOCS = refs.MODEL_DOCS_DIR
M = "VMK-X0001AB"  # 가상 모델 코드
REC = "202300000001"  # 가상 실적번호
DAY = "2023-12-12"


def jentry(name: str, obj: dict, **pick) -> tuple[dict, bytes]:
    data = dumps(obj, ensure_ascii=False).encode()
    return {"name": name, "text": data.decode(), **pick}, data


def product_folder(top: str = M, day: str = DAY) -> list[tuple[dict, bytes]]:
    """실제 사례와 같은 모양: 모델 폴더 / {모델} 3공장.xlsx · 수입신고서.json · 정밀 실적 {실적} (날짜) / {실적} 시험성적서.json.
    수입신고서에는 모델·신고수리일, 시험성적서에는 모델 목록 없이 실적번호·승인일만."""
    return [
        entry(f"{top}/{M} 3공장.xlsx", xlsx("제품 정보", [["모델", M], ["공장", "3공장"]])),
        jentry(f"{top}/수입신고서.json", decl(REC, M, accepted=DAY)),
        jentry(f"{top}/정밀 실적 {REC} ({day})/{REC} 시험성적서.json", report(REC, approval=DAY)),
    ]


def paths(f: dict) -> list[str]:
    return [t["path"] for t in f["targets"]]


def test_product_folder_goes_to_product_dir_with_structure(mock_drive):  # noqa: F811
    st = mock_drive
    before = {k: list(v) for k, v in st.tree.items() if k in ("ra", "da", "sa")}
    preview, saved = run("A", product_folder())
    files = by(preview)
    assert all(f["status"] == "planned" for f in files.values()), {
        n: f["reason"] for n, f in files.items()
    }
    assert {f["placement"] for f in files.values()} == {"product"}
    assert {f["placed_by"] for f in files.values()} == {"auto"}
    assert paths(files[f"{M}/{M} 3공장.xlsx"]) == [f"A사/{DOCS}/{M}/{M} 3공장.xlsx"]
    assert paths(files[f"{M}/수입신고서.json"]) == [f"A사/{DOCS}/{M}/수입신고서.json"]
    rep = files[f"{M}/정밀 실적 {REC} ({DAY})/{REC} 시험성적서.json"]
    assert paths(rep) == [f"A사/{DOCS}/{M}/정밀 실적 {REC} ({DAY})/{REC} 시험성적서.json"]
    assert rep["models"] == [M] and rep["record"] == REC and rep["approved"] == DAY
    # 근거: 엑셀은 폴더 이름(아는 모델), JSON은 내용
    assert "폴더 이름" in files[f"{M}/{M} 3공장.xlsx"]["place_why"]
    assert "JSON 내용" in files[f"{M}/수입신고서.json"]["place_why"]
    assert saved["saved"] == 3 and saved["failed"] == 0
    model_dir = kids(st.tree, "pa")[M]["id"]
    assert set(kids(st.tree, model_dir)) == {
        f"{M} 3공장.xlsx",
        "수입신고서.json",
        f"정밀 실적 {REC} ({DAY})",
    }
    # 선적서류·결과물·처리완료에는 아무것도 두지 않음
    assert {k: st.tree[k] for k in before} == before


def test_shipping_folder_stays_shipping(mock_drive):  # noqa: F811
    pairs = [
        entry("새 폴더/CI.xlsx", ci("INV-1")),
        entry("새 폴더/PL.xlsx", pl("INV-1", BL1)),
        entry("새 폴더/B-L.pdf", bl_doc(BL1)),
    ]
    preview, saved = run("A", pairs)
    files = by(preview)
    assert {f["placement"] for f in files.values()} == {"shipping"}
    assert all(p.startswith(f"A사/{SD}/") for f in files.values() for p in paths(f))
    assert saved["saved"] == 3


def test_mixed_folder_split_per_file_and_unclear_only_held(mock_drive):  # noqa: F811
    pairs = [
        entry("혼합/CI.xlsx", ci("INV-1")),
        entry("혼합/PL.xlsx", pl("INV-1", BL1)),
        jentry(f"혼합/{M}/수입신고서.json", decl(REC, M, accepted=DAY)),
        entry(f"혼합/{M}/라벨.png", PHOTO),
        entry("혼합/메모.png", b"\x89PNG memo"),  # 근거 없음(같은 폴더에 두 종류가 섞임)
    ]
    preview, saved = run("A", pairs)
    files = by(preview)
    assert files["혼합/CI.xlsx"]["placement"] == "shipping"
    assert paths(files["혼합/PL.xlsx"])[0].startswith(f"A사/{SD}/2026.12 {BL1}/")
    assert paths(files[f"혼합/{M}/수입신고서.json"]) == [f"A사/{DOCS}/{M}/수입신고서.json"]
    assert paths(files[f"혼합/{M}/라벨.png"]) == [f"A사/{DOCS}/{M}/라벨.png"]
    memo = files["혼합/메모.png"]
    assert memo["status"] == "need_check" and memo["placement"] == "unknown"
    assert "섞임" in memo["reason"] and memo["bundle_key"] == "unknown:혼합"
    assert saved["saved"] == 4  # 메모만 빼고


def test_no_evidence_is_held_not_guessed(mock_drive):  # noqa: F811
    pairs = [
        entry("아무 폴더/사진1.png", PHOTO),
        entry("아무 폴더/표.xlsx", xlsx("목록", [["a", 1]])),
    ]
    preview, _ = run("A", pairs, save=False)
    for f in by(preview).values():
        assert f["status"] == "need_check" and f["placement"] == "unknown"
        assert "근거가 없음" in f["reason"]


def test_manual_place_per_file_needs_required_info(mock_drive):  # noqa: F811
    base = [
        entry("혼합/PL.xlsx", pl("INV-1", BL1)),
        jentry(f"혼합/{M}/수입신고서.json", decl(REC, M)),
    ]
    # 현품사진으로 지정했지만 모델 근거가 없으면 확인 필요(지정만으로 통과하지 않음)
    p1, _ = run("A", [*base, entry("혼합/메모.png", PHOTO, place="product")], save=False)
    memo = by(p1)["혼합/메모.png"]
    assert (
        memo["status"] == "need_check"
        and memo["placed_by"] == "manual"
        and "모델" in memo["reason"]
    )
    # 모델까지 지정 → 그 파일만 현품사진 / 모델 폴더
    p2, _ = run(
        "A", [*base, entry("혼합/메모.png", PHOTO, place="product", models=[M])], save=False
    )
    memo = by(p2)["혼합/메모.png"]
    assert memo["status"] == "planned" and paths(memo) == [f"A사/{DOCS}/{M}/메모.png"]
    assert "직접 지정" in memo["place_why"]
    assert by(p2)["혼합/PL.xlsx"]["placed_by"] == "auto"  # 다른 파일에는 적용하지 않음
    # 선적서류로 지정: B/L을 확인(입력)해야 함
    p3, _ = run("A", [*base, entry("혼합/메모.png", PHOTO, place="shipping")], save=False)
    assert by(p3)["혼합/메모.png"]["placement"] == "shipping"
    p4, _ = run("A", [*base, entry("혼합/메모.png", PHOTO, place="shipping", bl=BL1)], save=False)
    memo = by(p4)["혼합/메모.png"]
    assert memo["status"] == "planned" and paths(memo)[0].startswith(f"A사/{SD}/2026.12 {BL1}/")


def test_manual_place_against_content_needs_reconfirm(mock_drive):  # noqa: F811
    loose = entry("CI.xlsx", ci("INV-1"), place="product", models=[M])
    p1, _ = run("A", [loose], save=False)
    f = by(p1)["CI.xlsx"]
    assert (
        f["status"] == "need_check" and f["conflict"] is True and "원본 내용과 다름" in f["reason"]
    )
    forced = entry("CI.xlsx", ci("INV-1"), place="product", models=[M], place_force=True)
    p2, _ = run("A", [forced], save=False)
    f = by(p2)["CI.xlsx"]
    assert f["status"] == "planned" and paths(f) == [f"A사/{DOCS}/{M}/CI.xlsx"]
    assert "담당자 재확인" in f["place_why"]
    # JSON 수입신고서를 선적서류로 지정해도 같은 재확인
    j = jentry("수입신고서.json", decl(REC, M), place="shipping", bl=BL1)
    assert by(run("A", [j], save=False)[0])["수입신고서.json"]["conflict"] is True


def test_record_folder_date_conflict_is_held(mock_drive):  # noqa: F811
    preview, _ = run("A", product_folder(day="2023-12-13"), save=False)
    rep = by(preview)[f"{M}/정밀 실적 {REC} (2023-12-13)/{REC} 시험성적서.json"]
    assert rep["status"] == "need_check" and "승인일" in rep["reason"]


def test_existing_precise_folder_variant_reused(mock_drive):  # noqa: F811
    st = mock_drive
    st.tree["pa"].append(_d("pm", M))
    st.tree["pm"] = [_d("pr", f"정밀실적 {REC} ({DAY})")]
    st.tree["pr"] = []
    preview, saved = run("A", product_folder())
    rep = by(preview)[f"{M}/정밀 실적 {REC} ({DAY})/{REC} 시험성적서.json"]
    assert paths(rep) == [f"A사/{DOCS}/{M}/정밀실적 {REC} ({DAY})/{REC} 시험성적서.json"]
    assert [c["name"] for c in st.tree["pm"] if c["mimeType"] == ship.drive.FOLDER_MIME] == [
        f"정밀실적 {REC} ({DAY})"
    ]  # 새 '정밀 실적' 폴더를 만들지 않음
    assert saved["saved"] == 3


def test_other_shipper_record_blocks_even_when_placed(mock_drive, monkeypatch):  # noqa: F811
    monkeypatch.setattr(refs, "registry", lambda sid: refs.Registry(other_records={REC}))
    pairs = [jentry(f"{M}/수입신고서.json", decl(REC, M), place="product")]
    f = by(run("A", pairs, save=False)[0])[f"{M}/수입신고서.json"]
    assert f["status"] == "need_check" and "다른 화주" in f["reason"]


def test_retry_after_lost_response_no_duplicates(mock_drive):  # noqa: F811
    st = mock_drive
    st.lost_names = {"수입신고서.json"}
    _, first = run("A", product_folder())
    assert first["failed"] == 1
    _, again = run("A", product_folder())
    assert again["failed"] == 0 and again["already"] >= 1
    model_dir = kids(st.tree, "pa")[M]["id"]
    assert [c["name"] for c in st.tree[model_dir]].count("수입신고서.json") == 1


@pytest.mark.parametrize("place", ["product", "shipping"])
def test_classify_only_reports_placement_without_drive(mock_drive, place):  # noqa: F811
    st = mock_drive
    item = entry("혼합/메모.png", PHOTO, place=place, models=[M], bl=BL1)
    out = refs.classify_only("A", [item[0], jentry(f"혼합/{M}/수입신고서.json", decl(REC, M))[0]])
    f = by(out)["혼합/메모.png"]
    assert f["placement"] == place and f["placed_by"] == "manual"
    assert st.posts == 0


def test_untitled_bl_listing_models_stays_shipping(mock_drive):  # noqa: F811
    """실제 사례 회귀: 제목 없는 B/L(본문 B/L 번호 표기 + 품목 모델 코드)은 모델 코드가 있어도 선적서류(묶음 B/L 근거 유지).
    내용의 모델 코드는 선적서류 단서가 없을 때만 현품사진 근거로 쓴다."""
    pairs = [
        entry("건/CI.xlsx", ci("INV-9", ["Model", M])),
        entry("건/SUR.pdf", pdf("SHIPPER: VIRTUAL TRADING", f"B/L No: {BL1}", f"ITEM {M} 10 CTNS")),
        *product_folder(),
    ]
    preview, _ = run("A", pairs, save=False)
    files = by(preview)
    sur = files["건/SUR.pdf"]
    assert sur["placement"] == "shipping" and sur["status"] == "planned", sur["reason"]
    assert files["건/CI.xlsx"]["bl"] == BL1
    assert all(f["placement"] == "product" for n, f in files.items() if n.startswith(f"{M}/"))
