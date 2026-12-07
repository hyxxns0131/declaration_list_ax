"""A사: 수입신고서 JSON 모델 칸이 드라이브 모델 폴더 이름과 달라도 폴더 이름으로 찾는다(12/04)."""

from app.a3_judge.pipeline import service


def test_folder_name_indexed(monkeypatch):
    p = {"model": "OTHER NAME", "folder_name": "XYZ-A1234BK", "receipt_no": "202400000001"}
    rec = {"model": "R1", "folder_name": "정밀 실적 202400000002"}
    num = {"model": "R2", "folder_name": "202400000003"}
    monkeypatch.setattr(service, "products_for", lambda sid: [p, rec, num])
    monkeypatch.setattr(service, "valid_records", lambda sid, today=None: [])
    monkeypatch.setattr(service, "load_links", lambda sid: {})
    monkeypatch.setattr(service, "item_codes", lambda sid: {})
    ctx = service.build_context("A", [], [])
    assert ctx.products["XYZ-A1234BK"]["receipt_no"] == "202400000001"
    assert "202400000003" not in ctx.products


def test_photo_folder_counts_as_photo():
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import TAG_PHOTO, _photo_check
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_NOTE, HistoryRow

    ctx = JudgeContext(
        settings=merge_rules({}, {"photo_submission_mode": "per_declaration"}, "T"),
        history=[],
        products={},
    )
    row = HistoryRow(row_id="r1", shipper_id="T", model="XYZ-1")
    _photo_check(row, ctx)
    assert TAG_PHOTO in str(row.cells[C_NOTE].ai_value)
    ctx.photo_models = {"XYZ-1"}
    _photo_check(row, ctx)
    assert not row.cells[C_NOTE].ai_value


def test_strip_model_tags():
    from app.a3_judge.pipeline.judge_row import strip_model_tags

    assert strip_model_tags("에어프라이어(XYZ-E0810TW)") == "에어프라이어"
    assert strip_model_tags("전기보온밥솥(AB-ST1015FGSM)(AB-ST1015FWGM)") == "전기보온밥솥"
    assert strip_model_tags("내솥(불소수지코팅)") == "내솥(불소수지코팅)"
    assert strip_model_tags("유리 볼 (WHITE)") == "유리 볼 (WHITE)"


def test_english_keeps_own_model_only():
    from app.a3_judge.pipeline.judge_row import other_model_tags_off

    assert other_model_tags_off("AIR FRYER(XYZ-E0810TW)", "XYZ-E0820TB") == "AIR FRYER"
    assert other_model_tags_off("AIR FRYER(XYZ-E0820TB)", "XYZ-E0820TB") == "AIR FRYER(XYZ-E0820TB)"


def test_folder_record_used_when_rules_find_none():
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import FOLDER_RECORD_NOTE, _record
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_RECORD, HistoryRow
    from app.core.schema.record import Record

    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.records = [
        Record(record_no="202400000007", approved_on="2024-05-01", products=["XYZ-2155B"])
    ]
    row = HistoryRow(row_id="r1", shipper_id="T", model="XYZ-2155B")
    _record(row, None, ctx, "")
    cell = row.cells[C_RECORD]
    assert cell.ai_value == "202400000007 (2024.05.01)"
    assert FOLDER_RECORD_NOTE in cell.evidence[0].note


def test_folder_record_expired_is_explained():
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import _record
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_RECORD, HistoryRow
    from app.core.schema.record import Record

    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.records = [
        Record(
            record_no="202100000001",
            approved_on="2021-01-05",
            products=["XYZ-3055B"],
            status="만료",
        )
    ]
    row = HistoryRow(row_id="r1", shipper_id="T", model="XYZ-3055B")
    _record(row, None, ctx, "")
    cell = row.cells[C_RECORD]
    assert "만료" in cell.memo and str(cell.ai_value).startswith("202100000001")
    assert cell.flag == "need_check"


def test_bulk_excludes_expired_record_row():
    from app.a3_judge.item_sheet.bulk import _problems
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_RECORD, HistoryRow

    row = HistoryRow(row_id="r1", shipper_id="T", model="XYZ-3055B")
    row.set_ai(
        C_RECORD,
        "202100000001 (2021.01.05)",
        flag="need_check",
        memo="실적 …은(는) 만료 → 이 번호로 신고 불가",
    )
    assert any("만료 실적" in p for p in _problems([row], merge_rules({}, {}, "T")))


def test_item_code_korean_name_and_pdf_factory(monkeypatch):
    from app.a2_registry.drive_import import shipping_decl
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import judge_row
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_MAKER, C_NAME_KO, HistoryRow

    monkeypatch.setattr(
        shipping_decl, "decl_factories", lambda: {"XX000000009": {"name": "가상공장"}}
    )
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.item_codes = {
        "00955000400020": {
            "name_ko": "도자기 접시",
            "name_en": "PLATE",
            "factory_code": "XX000000009",
        }
    }
    row = judge_row(HistoryRow(row_id="r1", shipper_id="T", model="00955000400020"), ctx)
    assert row.cells[C_NAME_KO].ai_value == "도자기 접시"
    assert "XX000000009" in str(row.cells[C_MAKER].ai_value)


def test_item_code_row_uses_own_record():
    """B사 모양(품목코드 행): 제품 자체의 실적번호를 그대로 쓰고 확인 필요가 아니다(12/04)."""
    from datetime import date

    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import OWN_RECORD_NOTE, _record
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_RECORD, HistoryRow
    from app.core.schema.record import Record

    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.today = date(2026, 12, 4)
    ctx.records = [
        Record(
            record_no="202400000011",
            approved_on="2024-05-01",
            materials=["유리제"],
            products=["1234567"],
        ),
        Record(
            record_no="202400000012",
            approved_on="2025-05-01",
            materials=["유리제", "PP"],
            products=["9999"],
        ),
    ]
    row = HistoryRow(row_id="r1", shipper_id="T", model="1234567")
    _record(row, None, ctx, "")
    cell = row.cells[C_RECORD]
    assert str(cell.ai_value).startswith("202400000011")
    assert cell.flag == "ok"
    assert cell.evidence[0].note == OWN_RECORD_NOTE


def test_photo_folder_by_record_no():
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import _photo_check
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_NOTE, C_RECORD, HistoryRow

    ctx = JudgeContext(
        settings=merge_rules({}, {"photo_submission_mode": "per_declaration"}, "T"),
        history=[],
        products={},
    )
    ctx.photo_models = {"202400000011"}
    row = HistoryRow(row_id="r1", shipper_id="T", model="1234567")
    row.set_ai(C_RECORD, "202400000011 (2024.05.01)", [])
    _photo_check(row, ctx)
    assert not row.cells[C_NOTE].ai_value


def test_photo_folder_by_english_name():
    from app.a3_judge.pipeline.judge_row import _photo_by_name

    folders = {"STONEWARE+(PALM+BOWL)+2.5미만", "WOOD TRAY (3)", "BLACK POT"}
    assert _photo_by_name("STONEWARE PALM BOWL", folders)
    assert _photo_by_name("WOOD TRAY", folders)
    assert _photo_by_name("BLACK POT 20CM", folders)
    assert not _photo_by_name("GLASS CUP", folders)


def test_maker_code_by_company_core_name():
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import _code_by_name, company_core
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.record import Record

    assert company_core("ABC Ceramics Co., Ltd.") == company_core("ABC CERAMICS LIMITED")
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.records = [
        Record(record_no="1", factory_name="ABC CERAMICS LIMITED", factory_code="CN0001")
    ]
    assert _code_by_name("ABC Ceramics Co., Ltd.", ctx) == ("ABC CERAMICS LIMITED", "CN0001")
    ctx.records.append(
        Record(record_no="2", factory_name="ABC Ceramics Co.", factory_code="CN0002")
    )
    assert _code_by_name("ABC Ceramics Co., Ltd.", ctx) is None  # 코드 2개면 고르지 않음


def test_known_candidate():
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import _known_candidate
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.record import Record

    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    ctx.records = [Record(record_no="1", factory_code="CN0002")]
    cands = [{"code": "CN0001"}, {"code": "CN0002"}]
    assert _known_candidate(cands, ctx) == "CN0002"
    ctx.records.append(Record(record_no="2", factory_code="CN0001"))
    assert _known_candidate(cands, ctx) == ""


def test_no_source_note_when_nothing_registered():
    """12/04 LSY: 탭 2 신고서·실적·이력이 모두 없으면 비고에 이유(등록 자료 없음)를 적는다."""
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import NO_SOURCE_NOTE, TAG_NO_SOURCE, judge_row
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import HistoryRow

    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    out = judge_row(HistoryRow(row_id="n1", shipper_id="T", model="12345678901234"), ctx)
    assert f"{TAG_NO_SOURCE}: {NO_SOURCE_NOTE}" in out.text("비고")


def test_same_record_same_spec_follows_history():
    """12/04 LSY(A기업 특이사항): 같은 실적을 쓴 이력 행의 재질 구분을 따른다. 갈리면 두지 않음."""
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import _spec_from_same_record
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import HistoryRow

    rec, spec = "실적접수번호 (승인일)", "재질 구분 (깊이·용량·용도)"
    old = HistoryRow(row_id="h1", shipper_id="T", model="AF-1")
    old.set_ai(rec, "202300233982 (2023.04.25)")
    old.set_ai(spec, "액체를 채웠을 때 깊이 2.5 cm 이상")
    new = HistoryRow(row_id="n1", shipper_id="T", model="AF-2")
    new.set_ai(rec, "202300233982 (2023.04.25)")
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[old], products={})
    _spec_from_same_record(new, ctx)
    assert new.text(spec) == "액체를 채웠을 때 깊이 2.5 cm 이상"
    other = HistoryRow(row_id="h2", shipper_id="T", model="AF-3")
    other.set_ai(rec, "202300233982")
    other.set_ai(spec, "깊이 2.5 cm 미만")
    again = HistoryRow(row_id="n2", shipper_id="T", model="AF-4")
    again.set_ai(rec, "202300233982")
    _spec_from_same_record(
        again, JudgeContext(settings=merge_rules({}, {}, "T"), history=[old, other], products={})
    )
    assert again.text(spec) == ""


def test_spec_required_for_glass_only():
    """12/04 LSY: 유리제·도자기제·법랑·옹기류면 재질 구분 필수(입력 필요 + 품목사항 막음), 다른 재질은 상관없음."""
    from app.a3_judge.item_sheet.bulk import spec_missing
    from app.a3_judge.pipeline.judge_row import _spec
    from app.core.schema.history import C_MATERIAL, C_SPEC, HistoryRow

    glass = HistoryRow(row_id="g", shipper_id="T", model="AF-1")
    glass.set_ai(C_MATERIAL, "도자기제")
    _spec(glass)
    assert glass.cells[C_SPEC].flag == "need_input" and spec_missing(glass)
    steel = HistoryRow(row_id="s", shipper_id="T", model="AF-2")
    steel.set_ai(C_MATERIAL, "금속제(스테인레스)")
    _spec(steel)
    assert not spec_missing(steel)


def test_spec_from_past_same_material():
    """12/05: 같은 모델 이력에 재질 구분이 있고 재질이 같으면 그 값(이력 근거)."""
    from app.a3_judge.pipeline.judge_row import _spec_from_past
    from app.core.schema.history import C_MATERIAL, C_SPEC, HistoryRow

    past = HistoryRow(row_id="p1", shipper_id="B", model="M1")
    past.set_ai(C_MATERIAL, "도자기제", [])
    past.set_ai(C_SPEC, "깊이 2.5cm 이상 · 용량 1.1L 미만", [])
    row = HistoryRow(row_id="r1", shipper_id="B", model="M1")
    row.set_ai(C_MATERIAL, "도자기제", [])
    _spec_from_past(row, past)
    assert row.text(C_SPEC) == "깊이 2.5cm 이상 · 용량 1.1L 미만"
    other = HistoryRow(row_id="r2", shipper_id="B", model="M1")
    other.set_ai(C_MATERIAL, "유리제", [])
    _spec_from_past(other, past)
    assert other.text(C_SPEC) == ""


def test_spec_from_report_by_part_and_color(monkeypatch):
    """12/05 B사 성적서 모양: 부위(볼/접시)·색마다 검체. 제품명 BOWL → 볼 깊이 2.5cm 이상."""
    from app.a3_judge.pipeline import judge_row as jr
    from app.core.schema.history import C_NAME_EN, HistoryRow
    from app.core.schema.record import Record, SamplePart

    rec = Record(
        record_no="202500000001",
        sample_parts=[
            SamplePart(material="도자기제", part="볼 *2.5cm이상", color="연보라색(BLUE BELL)"),
            SamplePart(material="도자기제", part="접시 *2.5cm 미만", color="연갈색(NUTMEG)"),
            SamplePart(material="도자기제", part="볼 *2.5cm 이상", color="연갈색(NUTMEG)"),
        ],
    )

    class Ctx:
        records = [rec]

    monkeypatch.setattr(jr, "_row_record_nos", lambda row, ctx: ["202500000001"])
    bowl = HistoryRow(row_id="r1", shipper_id="B", model="1")
    bowl.set_ai(C_NAME_EN, "NUTMEG BOWL 15CM", [])
    got = jr._spec_from_reports(bowl, Ctx())  # type: ignore[arg-type]
    assert got and got[0] == "깊이 2.5cm 이상"
    plate = HistoryRow(row_id="r2", shipper_id="B", model="2")
    plate.set_ai(C_NAME_EN, "NUTMEG PLATE", [])
    got = jr._spec_from_reports(plate, Ctx())  # type: ignore[arg-type]
    assert got and got[0] == "깊이 2.5cm 미만"
    unknown = HistoryRow(row_id="r3", shipper_id="B", model="3")
    unknown.set_ai(C_NAME_EN, "WHITE SET", [])
    assert jr._spec_from_reports(unknown, Ctx()) is None  # type: ignore[arg-type]


def test_spec_from_file_names(monkeypatch):
    """12/05: 'STONEWARE+(MARINE+BOWL)+2.5미만.pdf' 같은 사진 파일 이름의 깊이로 재질 구분."""
    from app.a2_registry.drive_import.service import spec_from_file_name
    from app.a3_judge.pipeline import judge_row as jr
    from app.core.schema.history import C_NAME_EN, HistoryRow

    assert spec_from_file_name("STONEWARE+(MARINE+BOWL)+2.5미만.pdf") == (
        "STONEWARE (MARINE BOWL)",
        "깊이 2.5cm 미만",
    )
    assert spec_from_file_name("STONEWARE (PALM BOWL).png") is None

    class Ctx:
        photo_specs = [
            {"name": "STONEWARE (MARINE BOWL)", "spec": "깊이 2.5cm 미만", "record_no": "1"},
            {"name": "STONEWARE (PALM BOWL)", "spec": "깊이 2.5cm 이상", "record_no": "1"},
        ]

    monkeypatch.setattr(jr, "_row_record_nos", lambda row, ctx: ["1"])
    row = HistoryRow(row_id="r1", shipper_id="B", model="1")
    row.set_ai(C_NAME_EN, "STONEWARE(MARINE BOWL)", [])
    got = jr._spec_from_file_names(row, Ctx())  # type: ignore[arg-type]
    assert got and got[0] == "깊이 2.5cm 미만"


def test_spec_from_report_part_and_color_together(monkeypatch):
    """부위만으로는 둘 이상이면 색까지 같이 맞는 검체(12/05)."""
    from app.a3_judge.pipeline import judge_row as jr
    from app.core.schema.history import C_NAME_EN, HistoryRow
    from app.core.schema.record import Record, SamplePart

    rec = Record(
        record_no="1",
        sample_parts=[
            SamplePart(material="도자기제", part="볼 *2.5cm이상", color="연두색(PALM)"),
            SamplePart(material="도자기제", part="볼 *2.5cm미만", color="진파란색(MARINE)"),
            SamplePart(material="도자기제", part="접시 *2.5cm 미만", color="연두색(PALM)"),
        ],
    )

    class Ctx:
        records = [rec]

    monkeypatch.setattr(jr, "_row_record_nos", lambda row, ctx: ["1"])
    row = HistoryRow(row_id="r1", shipper_id="B", model="1")
    row.set_ai(C_NAME_EN, "STONEWARE (MARINE BOWL)", [])
    got = jr._spec_from_reports(row, Ctx())  # type: ignore[arg-type]
    assert got and got[0] == "깊이 2.5cm 미만" and "MARINE" in got[1]


def test_color_from_report(monkeypatch):
    """12/05: 색상 칸이 비면 성적서 검체 색(하나면 그것, 여럿이면 제품명에 든 색). 서류 색은 그대로."""
    from app.a3_judge.pipeline import judge_row as jr
    from app.core.schema.history import C_NAME_EN, COLOR_COLUMN, HistoryRow
    from app.core.schema.record import Record, SamplePart

    rec = Record(
        record_no="1",
        sample_parts=[
            SamplePart(part="볼", color="흰색(WHITE)"),
            SamplePart(part="볼", color="흰색"),
            SamplePart(part="볼", color="주황색(FLAME)"),
        ],
    )

    class Ctx:
        records = [rec]

        def rule(self, key, default=None):
            return True if key == "group_by_color" else default

    monkeypatch.setattr(jr, "_row_record_nos", lambda row, ctx: ["1"])
    row = HistoryRow(row_id="r1", shipper_id="B", model="1")
    row.set_ai(C_NAME_EN, "STONEWARE (FLAME) BOWL", [])
    jr._color_from_report(row, Ctx())  # type: ignore[arg-type]
    assert row.text(COLOR_COLUMN) == "주황색(FLAME)"
    unknown = HistoryRow(row_id="r2", shipper_id="B", model="2")
    unknown.set_ai(C_NAME_EN, "STONEWARE BOWL", [])
    jr._color_from_report(unknown, Ctx())  # type: ignore[arg-type]
    assert unknown.text(COLOR_COLUMN) == ""
    doc = HistoryRow(row_id="r3", shipper_id="B", model="3")
    doc.set_ai(COLOR_COLUMN, "파랑", [])
    jr._color_from_report(doc, Ctx())  # type: ignore[arg-type]
    assert doc.text(COLOR_COLUMN) == "파랑"


def test_report_value_kept_history_only_noted():
    """12/07 담당자 답변: 성적서로 정한 값을 두고, 같은 실적 이력 값이 다르면 메모로만."""
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import _spec_from_same_record
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.fields import Evidence
    from app.core.schema.history import C_RECORD as rec
    from app.core.schema.history import C_SPEC as spec
    from app.core.schema.history import HistoryRow

    old = HistoryRow(row_id="h1", shipper_id="T", model="AF-1")
    old.set_ai(rec, "202300233982 (2023.04.25)")
    old.set_ai(spec, "액체를 채웠을 때 깊이 2.5 cm 이상")
    new = HistoryRow(row_id="n1", shipper_id="T", model="AF-2")
    new.set_ai(rec, "202300233982 (2023.04.25)")
    new.set_ai(spec, "깊이 2.5cm 미만, 가열조리용", [Evidence(source="TEST_REPORT", ref="x")])
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[old], products={})
    _spec_from_same_record(new, ctx)
    assert new.text(spec) == "깊이 2.5cm 미만, 가열조리용"
    assert "성적서 값과 다름" in new.cells[spec].memo


def test_glass_heat_without_depth_is_problem():
    """12/07: 유리제 가열조리용인데 깊이(2.5 이상·미만)를 못 정하면 문제 칸(입력 필요)."""
    from app.a3_judge.pipeline.context import JudgeContext
    from app.a3_judge.pipeline.judge_row import _spec
    from app.a4_settings.engine.service import merge_rules
    from app.core.schema.history import C_MATERIAL, C_SPEC, HistoryRow

    row = HistoryRow(row_id="g1", shipper_id="T", model="AF-9")
    row.set_ai(C_MATERIAL, "무착색유리제(가열조리용)")
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={})
    _spec(row, ctx)
    assert row.text(C_SPEC) == "가열조리용"
    assert row.cells[C_SPEC].flag == "need_input"
    _spec(row, ctx)  # 다시 판단해도(칸에 값이 남아 있어도) 문제 칸
    assert row.cells[C_SPEC].flag == "need_input"
    row.cells[
        C_SPEC
    ].final_value = "깊이 2.5cm 미만, 가열조리용"  # 담당자 확정(PATCH가 flag를 ok로)
    row.cells[C_SPEC].flag = "ok"
    _spec(row, ctx)
    assert row.cells[C_SPEC].flag != "need_input"
