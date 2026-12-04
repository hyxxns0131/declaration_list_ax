"""12/02 기업 피드백: 담당자가 직접 고친 값(예: A사 예외 — 기존 실적의 제조사 코드 사용)이
다시 판단해도 남고, 신고건 묶음·검역이력 시트·품목사항 엑셀에 같은 값으로 들어가는지. 가상 값."""

from app.a3_judge.grouping.keys import factory_key
from app.a3_judge.history_sheet.service import build_values
from app.a3_judge.item_sheet.build import build_item_sheet
from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import judge_row
from app.a4_settings.engine.service import merge_rules
from app.core.schema.document import ParsedDocument
from app.core.schema.fields import Field
from app.core.schema.history import C_MAKER, COLUMNS, HistoryRow

NOW = {"code": "CN1", "address": "NO.8 DEMO EAST ROAD, ALPHA TOWN", "status": "정상"}
PAST = {"code": "CN2", "address": "NO.25 SAMPLE WEST ROAD, BETA TOWN", "status": "정상"}
DOC = "No.8 Demo East Road, Alpha Town"  # 서류 주소는 CN1과 같음 → 자동이면 CN1


def _ctx() -> JudgeContext:
    co = ParsedDocument(
        doc_id="co1",
        shipper_id="T",
        folder_id="f",
        doc_type="CO",
        manufacturer_name="DEMO",
        manufacturer_address=DOC,
    )
    return JudgeContext(
        settings=merge_rules({"required_docs": ["CI"]}, {}, "T"),
        history=[],
        docs={"co1": co},
        factory_lookup=lambda name: ([NOW, PAST], "mock"),
    )


def _row() -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="T", model="M1", source_doc_ids=["co1"])
    r.cells[C_MAKER] = Field(final_value="DEMO (CN2)")  # 담당자가 기존 실적 코드로 바꿈
    r.cells["영문 제품명"] = Field(ai_value="RICE COOKER", final_value="RICE COOKER M1")
    r.cells["한글 제품명(모델넘버)"] = Field(final_value="전기밥솥(M1)")
    r.set_ai("카톤 수", 3)
    r.set_ai("순중량", 12.5)
    return r


def test_manual_maker_survives_rejudge_and_flows_everywhere():
    row = judge_row(judge_row(_row(), _ctx()), _ctx())  # 두 번 다시 판단해도
    assert row.text(C_MAKER) == "DEMO (CN2)"  # 화면·저장 값 유지
    assert row.cells[C_MAKER].final_value == "DEMO (CN2)"
    assert factory_key(row) == "CN2"  # 신고건 묶음도 고친 코드로

    vals = build_values("T", [row], [["r1"]], "2026-12-02 10:00")  # 검역이력 구글 시트
    assert vals[2][1 + list(COLUMNS).index(C_MAKER)] == "DEMO (CN2)"


def test_manual_names_go_to_item_sheet():
    sheet = build_item_sheet([judge_row(_row(), _ctx())])
    first = sheet.rows[0]
    assert "RICE COOKER M1" in first[0]  # 제품명 = 고친 영문 제품명
    assert first[1] == "전기밥솥(M1)"
