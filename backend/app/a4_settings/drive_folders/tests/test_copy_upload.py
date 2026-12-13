"""'자료 폴더 정리' 단순 사본 저장(12/11 HS) — 모의 Drive(메모리 트리, 실제 Drive 쓰기 없음). 가상 이름·코드만.

사용자가 고른 목적지(현품사진 및 한글표시 사항 / 선적서류) 하나에 고른 파일·폴더 전체를 그대로 복사한다.
파일 1개·여러 파일·폴더·중첩 폴더 × 두 목적지, 자동 분류가 안 되는 자료, 다른 화주 실적 JSON, 동명 같은/다른 내용,
목적지 변경 시 미리보기 무효, 부분 실패·재시도, 결과물·처리완료 미사용."""

import hashlib
from json import dumps

import pytest

from app.a4_settings.drive_folders import copy_upload as copy
from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.drive_folders.tests.test_reference_upload import decl
from app.a4_settings.drive_folders.tests.test_shipping_folders import (  # noqa: F401 — 픽스처
    PHOTO,
    SD,
    kids,
    mock_drive,
)
from app.a4_settings.drive_folders.tests.test_shipping_upload import BL1, ci

DOCS = refs.MODEL_DOCS_DIR
DIRS = {"product": DOCS, "shipping": SD}
UNKNOWN = b"no clue what this is"  # 자동 분류가 안 되는 자료


def item(name: str, data: bytes) -> tuple[dict, bytes]:
    return {"name": name, "sha256": hashlib.sha256(data).hexdigest()}, data


def run(sid: str, dest: str, pairs: list, *, save: bool = True, save_dest: str | None = None):
    items = [i for i, _ in pairs]
    preview = copy.plan(sid, dest, items)
    if not save:
        return preview, None
    ok = {f["name"] for f in preview["files"] if f["status"] != "need_check"}
    items = [{**i, "send": i["name"] in ok} for i in items]
    saved = copy.plan(
        sid,
        save_dest or dest,
        items,
        key=preview["key"],
        payloads={i["name"]: d for i, d in pairs if i["name"] in ok},
    )
    return preview, saved


def by(out: dict) -> dict[str, dict]:
    return {f["name"]: f for f in out["files"]}


def base_id(st, shipper_folder: str, dest: str) -> str:
    """화주 폴더 바로 아래 목적지 폴더(띄어쓰기 변형 포함) ID."""
    want = "".join(DIRS[dest].split())
    return next(c["id"] for c in st.tree[shipper_folder] if "".join(c["name"].split()) == want)


def tree_names(st, folder: str) -> dict:
    """폴더 아래 구조 → {이름: 하위 구조 또는 None(파일)}."""
    out = {}
    for c in st.tree.get(folder, []):
        out[c["name"]] = (
            tree_names(st, c["id"])
            if c["mimeType"] == "application/vnd.google-apps.folder"
            else None
        )
    return out


@pytest.fixture
def no_judgement(monkeypatch):
    """단순 사본은 등록 정보·자동 분류·B/L 판단을 쓰지 않는다 — 불리면 실패."""

    def boom(*a, **k):
        raise AssertionError("단순 사본 저장에서 판단 함수가 불림")

    monkeypatch.setattr(refs, "registry", boom)
    monkeypatch.setattr(refs, "classify", boom)
    monkeypatch.setattr(refs, "_bl_registry", boom)


@pytest.mark.parametrize("dest", ["product", "shipping"])
def test_single_file_goes_right_under_dest(mock_drive, no_judgement, dest):  # noqa: F811
    st = mock_drive
    preview, saved = run("A", dest, [item("메모.png", PHOTO)])
    f = by(preview)["메모.png"]
    assert f["status"] == "planned" and f["placement"] == dest and f["placed_by"] == "manual"
    assert [t["path"] for t in f["targets"]] == [f"A사/{DIRS[dest]}/메모.png"]
    assert preview["dest_path"] == f"A사/{DIRS[dest]}" and preview["file_count"] == 1
    assert saved["saved"] == 1 and saved["failed"] == 0
    assert "메모.png" in kids(st.tree, base_id(st, "a", dest))


@pytest.mark.parametrize("dest", ["product", "shipping"])
def test_many_files_and_nested_folders_keep_structure(mock_drive, no_judgement, dest):  # noqa: F811
    st = mock_drive
    pairs = [
        item("a.png", PHOTO),
        item("b.bin", UNKNOWN),
        item("묶음/CI.xlsx", ci("INV-9")),
        item("묶음/사진/p1.png", PHOTO + b"1"),
        item("묶음/사진/깊은/모름.dat", UNKNOWN + b"2"),
    ]
    preview, saved = run("A", dest, pairs)
    files = by(preview)
    assert all(f["status"] == "planned" for f in files.values())
    assert (
        files["묶음/사진/깊은/모름.dat"]["targets"][0]["path"]
        == f"A사/{DIRS[dest]}/묶음/사진/깊은/모름.dat"
    )
    assert saved["saved"] == 5 and saved["files_by_status"]["saved"] == 5
    got = tree_names(st, base_id(st, "a", dest))
    assert got["a.png"] is None and got["b.bin"] is None
    assert got["묶음"]["CI.xlsx"] is None
    assert got["묶음"]["사진"] == {"p1.png": None, "깊은": {"모름.dat": None}}


@pytest.mark.parametrize("dest", ["product", "shipping"])
def test_content_never_changes_dest_or_blocks(mock_drive, no_judgement, dest):  # noqa: F811
    """선적서류처럼 보이는 CI도, 다른 화주 실적·승인일 없는 수입신고서 JSON도 고른 목적지에 그대로."""
    data = dumps(decl("202300000001", "VMK-X0001AB"), ensure_ascii=False).encode()
    pairs = [item(f"{BL1}/CI.xlsx", ci("INV-1")), item("모델/수입신고서.json", data)]
    preview, saved = run("A", dest, pairs)
    for f in by(preview).values():
        assert f["status"] == "planned" and f["placement"] == dest
        assert f["targets"][0]["path"].startswith(f"A사/{DIRS[dest]}/")
    assert saved["saved"] == 2


def test_existing_spaced_base_folder_reused_or_created(mock_drive, no_judgement):  # noqa: F811
    """B사: '선적 서류'(띄어쓰기만 다름)는 그대로 쓰고, 없는 '현품사진 및 한글표시 사항'은 하나 만든다."""
    st = mock_drive
    _, saved = run("B", "shipping", [item("x.png", PHOTO)])
    assert saved["saved"] == 1 and "x.png" in kids(st.tree, "sb")
    preview, saved = run("B", "product", [item("y.png", PHOTO)])
    assert preview["files"][0]["targets"][0]["new_folder"] is True
    assert saved["saved"] == 1
    made = [c for c in st.tree["b"] if c["name"] == DOCS]
    assert len(made) == 1 and "y.png" in kids(st.tree, made[0]["id"])


@pytest.mark.parametrize("dest", ["product", "shipping"])
def test_same_name_same_content_not_duplicated_other_content_conflict(
    mock_drive,  # noqa: F811
    no_judgement,
    dest,
):  # noqa: F811
    st = mock_drive
    run("A", dest, [item("폴더/a.png", PHOTO), item("폴더/b.png", PHOTO + b"b")])
    folder = kids(st.tree, base_id(st, "a", dest))["폴더"]["id"]
    before = [dict(c) for c in st.tree[folder]]
    preview, saved = run("A", dest, [item("폴더/a.png", PHOTO), item("폴더/b.png", b"different")])
    files = by(preview)
    assert files["폴더/a.png"]["copy_state"] == "already"
    assert files["폴더/b.png"]["status"] == "need_check" and files["폴더/b.png"]["conflict"]
    assert "덮어쓰지 않음" in files["폴더/b.png"]["reason"]
    assert (
        saved["already"] == 1
        and saved["saved"] == 0
        and saved["files_by_status"]["need_check"] == 1
    )
    assert st.tree[folder] == before  # 중복도 덮어쓰기도 없음


def test_changing_dest_invalidates_preview(mock_drive, no_judgement):  # noqa: F811
    from app.core.errors import AppError

    st = mock_drive
    with pytest.raises(AppError) as e:
        run("A", "product", [item("a.png", PHOTO)], save_dest="shipping")
    assert e.value.code == "placement_changed"
    assert st.posts == 0


def test_dest_required(mock_drive, no_judgement):  # noqa: F811
    from app.core.errors import AppError

    with pytest.raises(AppError) as e:
        copy.plan("A", "", [item("a.png", PHOTO)[0]])
    assert e.value.code == "dest_required"


def test_partial_failure_then_retry_without_duplicates(mock_drive, no_judgement):  # noqa: F811
    st = mock_drive
    pairs = [
        item("f/1.png", PHOTO + b"1"),
        item("f/2.png", PHOTO + b"2"),
        item("f/3.png", PHOTO + b"3"),
    ]
    st.lost_names = {"2.png"}  # 올라갔지만 응답을 못 받음 → 실패, 남은 것은 미처리
    _, first = run("A", "product", pairs)
    assert (first["saved"], first["failed"], first["skipped"]) == (1, 1, 1)
    _, again = run("A", "product", pairs)
    assert again["failed"] == 0 and again["saved"] == 1 and again["already"] == 2
    folder = kids(st.tree, "pa")["f"]["id"]
    assert sorted(c["name"] for c in st.tree[folder]) == ["1.png", "2.png", "3.png"]


def test_bad_name_held_others_saved(mock_drive, no_judgement):  # noqa: F811
    _, saved = run("A", "product", [item("ok.png", PHOTO), item("나쁜:이름.png", PHOTO + b"x")])
    assert saved["saved"] == 1 and saved["files_by_status"]["need_check"] == 1


@pytest.mark.parametrize("dest", ["product", "shipping"])
def test_never_touches_result_or_done_folders(mock_drive, no_judgement, dest):  # noqa: F811
    st = mock_drive
    before = {k: list(st.tree[k]) for k in ("ra", "da")}
    run("A", dest, [item("결과물/a.png", PHOTO), item("처리완료/b.png", PHOTO + b"b")])
    assert {k: st.tree[k] for k in before} == before
    got = tree_names(st, base_id(st, "a", dest))
    assert got["결과물"] == {"a.png": None} and got["처리완료"] == {
        "b.png": None
    }  # 목적지 안의 하위 폴더일 뿐
