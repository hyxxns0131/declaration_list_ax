"""'자료 폴더 정리' 다른 화주 실적번호(12/11) — 모의 Drive(메모리 트리, 실제 Drive 쓰기 없음). 가상 모델·실적번호만.

- 운영 모드: 다른 화주에만 등록된 실적번호는 그대로 막는다(담당자 확인 값도 무시).
- 개발·프로토타입 모드: 담당자가 배치 위치·모델·실적번호를 확인(other_ok)하기 전엔 확인 필요, 확인하면 경고만 남기고
  지금 화주의 연결 폴더에 사본만 저장한다. 실적의 화주 소속·등록 자료는 바꾸지 않는다.
- 승인일 확인 같은 다른 검증은 그대로. 분류·미리보기·저장이 같은 기준(classify)을 쓴다."""

import pytest

from app.a2_registry.records.service import list_records
from app.a4_settings.drive_folders import reference_upload as refs
from app.a4_settings.drive_folders.tests.test_reference_placement import (
    DAY,
    DOCS,
    REC,
    M,
    paths,
    product_folder,
)
from app.a4_settings.drive_folders.tests.test_shipping_folders import (  # noqa: F401 — 픽스처
    by,
    kids,
    mock_drive,
    run,
)

REP = f"{M}/정밀 실적 {REC} ({DAY})/{REC} 시험성적서.json"


def confirmed(pairs: list, ok: bool = True) -> list:
    return [({**item, "other_ok": ok}, data) for item, data in pairs]


@pytest.fixture
def other_shipper_record(monkeypatch):
    """가상 실적번호 REC는 다른 화주에만 등록된 것으로 둔다(등록 정보 읽기만)."""
    monkeypatch.setattr(refs, "registry", lambda sid: refs.Registry(other_records={REC}))


def mode(monkeypatch, proto: bool) -> None:
    monkeypatch.setattr(refs, "prototype_mode", lambda: proto)


def test_prototype_mode_holds_until_confirmed(mock_drive, other_shipper_record, monkeypatch):  # noqa: F811
    mode(monkeypatch, True)
    st = mock_drive
    preview, saved = run("A", product_folder())
    files = by(preview)
    for name in (f"{M}/수입신고서.json", REP):
        f = files[name]
        assert (
            f["status"] == "need_check" and "다른 화주" in f["reason"] and "확인함" in f["reason"]
        )
        assert f["owner_confirmable"] is True and f["owner_warned"] is False
    # 실적번호와 상관없는 제품 엑셀은 그대로 저장, 확인 전 파일은 보내지 않음
    assert files[f"{M}/{M} 3공장.xlsx"]["status"] == "planned"
    assert saved["saved"] == 1
    model_dir = kids(st.tree, "pa")[M]["id"]
    assert set(kids(st.tree, model_dir)) == {f"{M} 3공장.xlsx"}


def test_prototype_mode_confirmed_saves_copy_with_warning(
    mock_drive,  # noqa: F811
    other_shipper_record,
    monkeypatch,
):
    mode(monkeypatch, True)
    st = mock_drive
    records_before = [r.model_dump() for r in list_records(None)]
    others_before = {k: list(v) for k, v in st.tree.items() if k in ("ra", "da", "sa")}
    preview, saved = run("A", confirmed(product_folder()))
    files = by(preview)
    assert all(f["status"] == "planned" for f in files.values()), {
        n: f["reason"] for n, f in files.items()
    }
    rep = files[REP]
    assert rep["owner_warned"] is True and rep["owner_confirmable"] is False
    assert rep["evidence"][0].startswith("⚠ 경고: 다른 화주에 등록된 실적번호")
    # 지금 화주(A)의 연결 폴더 아래 선택한 기본 폴더, 내부 구조 그대로
    assert paths(rep) == [f"A사/{DOCS}/{REP}"]
    assert saved["saved"] == 3 and saved["failed"] == 0
    model_dir = kids(st.tree, "pa")[M]["id"]
    assert set(kids(st.tree, model_dir)) == {
        f"{M} 3공장.xlsx",
        "수입신고서.json",
        f"정밀 실적 {REC} ({DAY})",
    }
    # 선적서류·결과물·처리완료에는 새로 두지 않음, 실적의 화주 소속·등록 자료는 그대로
    assert {k: st.tree[k] for k in others_before} == others_before
    assert [r.model_dump() for r in list_records(None)] == records_before


def test_production_mode_still_blocks_even_if_confirmed(
    mock_drive,  # noqa: F811
    other_shipper_record,
    monkeypatch,
):
    mode(monkeypatch, False)
    st = mock_drive
    preview, saved = run("A", confirmed(product_folder()))
    files = by(preview)
    for name in (f"{M}/수입신고서.json", REP):
        f = files[name]
        assert f["status"] == "need_check" and "화주를 확인하세요" in f["reason"]
        assert f["owner_confirmable"] is False and f["owner_warned"] is False
    assert saved["saved"] == 1
    model_dir = kids(st.tree, "pa")[M]["id"]
    assert set(kids(st.tree, model_dir)) == {f"{M} 3공장.xlsx"}


def test_confirm_does_not_skip_approval_date_check(mock_drive, other_shipper_record, monkeypatch):  # noqa: F811
    """확인함은 다른 화주 실적 검사만 경고로 바꾼다: 폴더 날짜와 원본 승인일이 다르면 여전히 확인 필요."""
    mode(monkeypatch, True)
    preview, _ = run("A", confirmed(product_folder(day="2023-12-13")), save=False)
    f = by(preview)[f"{M}/정밀 실적 {REC} (2023-12-13)/{REC} 시험성적서.json"]
    assert f["status"] == "need_check" and "승인일" in f["reason"]
    assert f["owner_warned"] is True  # 다른 화주 검사는 경고로 바뀌었지만 승인일 검사가 막음


def test_classify_only_and_preview_use_same_rule(mock_drive, other_shipper_record, monkeypatch):  # noqa: F811
    mode(monkeypatch, True)
    st = mock_drive
    items = [i for i, _ in product_folder()]
    held = by(refs.classify_only("A", items))[REP]
    ok = by(refs.classify_only("A", [{**i, "other_ok": True} for i in items]))[REP]
    assert held["status"] == "need_check" and ok["status"] == "planned" and ok["owner_warned"]
    assert st.posts == 0  # 분류 단계는 Drive를 보지 않음


def test_prototype_mode_follows_dev_envs(monkeypatch):
    """APP_ENV가 rules/customs_code.json dev_envs(local·demo)일 때만 프로토타입 모드."""
    from app.core.config import get_settings

    for env, want in (("local", True), ("demo", True), ("production", False)):
        monkeypatch.setenv("APP_ENV", env)
        get_settings.cache_clear()
        assert refs.prototype_mode() is want
    get_settings.cache_clear()
