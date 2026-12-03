"""라벨 읽기 저장 — 재질 관련 값만, 제조자·화주 정보는 저장 안 함. 저장한 라벨 재질로 비고 경고. 가상 값."""

import pytest

from app.a3_judge.label_read import service
from app.a3_judge.label_read.fields import LabelFields
from app.a3_judge.label_read.material_map import MappedTerm, MaterialMap
from app.a3_judge.label_read.store import load
from app.core.config import get_settings


@pytest.fixture()
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    yield tmp_path
    get_settings.cache_clear()


def _fake_read(shipper_id, model, *_):
    f = LabelFields(
        model=model,
        model_confirmed=True,
        material="304 스테인리스. 강화유리",
        maker="VIRTUAL KETTLE FACTORY",
        origin="중국",
        dropped=4,
    )
    m = MaterialMap(
        terms=[
            MappedTerm(raw="스테인리스", code_name="스테인레스", how="표기 차이"),
            MappedTerm(raw="강화유리", how="못 맞춤"),
        ]
    )
    return service.LabelResult(ok=True, fields=f, materials=m, source="DEMO-K01 라벨.xlsx")


def test_store_keeps_only_material_fields(data_dir, monkeypatch):
    monkeypatch.setattr(service, "read_model_label", _fake_read)
    out = service.read_and_store("A", "DEMO-K01")
    assert out["ok"] and out["maker"] == "VIRTUAL KETTLE FACTORY"  # 이번 응답에만
    saved = load("A", "DEMO-K01")
    assert saved and saved.code_names == ["스테인레스"] and saved.unknown == ["강화유리"]
    raw = next((data_dir / "label_reads" / "A").glob("*.json")).read_text(encoding="utf-8")
    assert "VIRTUAL KETTLE FACTORY" not in raw and "중국" not in raw  # 제조자·제조국은 저장 안 함


def test_read_failure_not_stored(data_dir, monkeypatch):
    monkeypatch.setattr(
        service,
        "read_model_label",
        lambda s, m, *_: service.LabelResult(reason="라벨·현품사진 파일 없음"),
    )
    out = service.read_and_store("A", "DEMO-K02")
    assert not out["ok"] and out["reason"] and load("A", "DEMO-K02") is None


def test_saved_label_drives_warning(data_dir, monkeypatch):
    """저장한 라벨 재질이 재질 칸과 다르면 비고 '⚠️ 라벨 재질:'(값은 안 바꿈)."""
    from app.a3_judge.pipeline import judge_row
    from app.a3_judge.pipeline.context import JudgeContext
    from app.core.schema.history import C_MATERIAL, HistoryRow

    monkeypatch.setattr(service, "read_model_label", _fake_read)
    service.read_and_store("A", "DEMO-K01")
    row = HistoryRow(row_id="r1", shipper_id="A", model="DEMO-K01")
    row.set_ai(C_MATERIAL, "도자기제")
    from app.a4_settings.engine.service import merge_rules

    ctx = JudgeContext(
        settings=merge_rules({"required_docs": ["CI"]}, {}, "A"),
        history=[],
        known_materials=frozenset({"도자기제", "스테인레스", "유리제"}),
    )
    judge_row._label_check(row, ctx)
    assert "라벨 재질" in row.text("비고") and row.text(C_MATERIAL) == "도자기제"


def test_label_warning_uses_mapped_code_name():
    """12/01 시험: '금속제(스테인레스 스틸)'은 모달에서 스테인레스로 맞췄는데 비고는 '어떤 재질인지 확인'이었다.
    맞춘 코드명으로 비교하면 '라벨에는 스테인레스 — 신고 재질과 다름'이 된다."""
    from app.a3_judge.material.label_diff import label_warning

    known = {"스테인레스", "폴리프로필렌", "금속제(불소수지도장)"}
    msg = label_warning(
        ["금속제(불소수지도장)", "폴리프로필렌"], ["폴리프로필렌", "스테인레스"], None, known
    )
    assert msg and "라벨에는 스테인레스" in msg
