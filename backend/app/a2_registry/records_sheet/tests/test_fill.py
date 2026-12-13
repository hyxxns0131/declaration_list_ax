from app.a2_registry.records_sheet import fill
from app.core.schema.history import C_MATERIAL, C_RECORD, COLOR_COLUMN, HistoryRow
from app.core.schema.record import Record, SamplePart


def _row(record: str, material: str, color: str = "") -> HistoryRow:
    r = HistoryRow(row_id=record + material, shipper_id="B")
    r.set_ai(C_RECORD, record)
    r.set_ai(C_MATERIAL, material)
    if color:
        r.set_ai(COLOR_COLUMN, color)
    return r


def test_rows_by_record_and_parts():
    rows = [
        _row("202300000001 (2023.01.02)", "고무제, 폴리프로필렌", "흰색"),
        _row("202300000001 (2023.01.02)", "폴리프로필렌", "검정"),
        _row("202400000009 (2024.01.02)", "유리제"),
    ]
    by = fill.rows_by_record(rows)
    assert len(by["202300000001"]) == 2
    parts = fill.parts_from_history(by["202300000001"])
    assert [p.material for p in parts] == ["고무제", "폴리프로필렌"]
    assert all(p.color == "흰색, 검정" for p in parts)


def test_fill_record_keeps_existing_and_uses_unipass(monkeypatch):
    monkeypatch.setattr(
        fill, "_approval", lambda no, pre: {"applied": "2023-01-01", "ntfc": "2BB2023100000001"}
    )
    rec = Record(record_no="202300000001")
    done = fill.fill_record(rec, [_row("202300000001", "도자기제")], ["2BB"])
    assert set(done) == {"신청일", "검체 재질"}
    assert rec.applied_on == "2023-01-01" and rec.sample_parts[0].material == "도자기제"
    assert {e.source for e in rec.evidence} == {"UNIPASS", "HISTORY"}
    kept = Record(
        record_no="202300000002",
        applied_on="2020-01-01",
        sample_parts=[SamplePart(material="유리제")],
    )
    assert fill.fill_record(kept, [_row("202300000002", "도자기제")], ["2BB"]) == []
    assert kept.sample_parts[0].material == "유리제"


def test_fill_record_without_unipass():
    rec = Record(record_no="202300000003")
    assert fill.fill_record(rec, [], None) == []
    assert rec.applied_on is None


def test_db_samples_a_style_and_b_style():
    a = [
        {
            "실적접수번호": "202300000001.0",
            "부품": "뚜껑",
            "검체 재질": "금속제",
            "재질 구분": "금속제, 고무제",
        },
        {"실적접수번호": "202300000001.0", "재질 구분": "금속제, 고무제", "자동 비고": "서류"},
    ]
    assert [(p.material, p.part) for p in fill.db_samples(a)] == [("금속제", "뚜껑")]
    b = [
        {"실적접수번호": "202300000002.0", "재질 구분": "도자기제", "색상": "CHAMBRAY BOWL"},
        {"실적접수번호": "202300000002.0", "재질 구분": "도자기제", "색상": "-"},
    ]
    got = fill.db_samples(b)
    assert [(p.material, p.color) for p in got] == [("도자기제", "CHAMBRAY BOWL"), ("도자기제", "")]


def test_fill_record_from_db_fills_only_blanks():
    rec = Record(
        record_no="202300000002",
        sample_parts=[SamplePart(), SamplePart(material="고무제", color="검정")],
    )
    db = [
        {
            "실적접수번호": "202300000002",
            "부품": "본체",
            "검체 재질": "도자기제",
            "색상": "흰색",
            "신청일": "2023-01-05 00:00:00",
            "규격 구분": "깊이 2.5cm 이상",
        },
        {"실적접수번호": "202300000002", "부품": "패킹", "검체 재질": "고무제", "색상": "회색"},
    ]
    done = fill.fill_record(rec, [], None, db)
    assert "신청일" in done and rec.applied_on == "2023-01-05"
    assert rec.spec_class == ""  # 규격 구분은 넣지 않음(성적서 아님, HS 12/08)
    assert (rec.sample_parts[0].material, rec.sample_parts[0].part) == ("도자기제", "본체")
    assert (rec.sample_parts[1].part, rec.sample_parts[1].color) == ("패킹", "검정")


def test_db_color_list_picks_color_named_in_part():
    """실적DB 색상 칸이 여러 색이면 검체 부위 이름에 든 색 하나만, 부위가 다른 검체에는 붙이지 않는다(12/08)."""
    from app.a2_registry.records_sheet.fill import merge_parts
    from app.core.schema.record import SamplePart

    have = [
        SamplePart(material="도자기제", part="RED SPOON (2.5 미만)"),
        SamplePart(material="도자기제", part="GREEN BOWL (2.5 이상)"),
    ]
    got = [SamplePart(material="도자기제", part="SPOON", color="RED, BLUE, GREEN SPOON")]
    merge_parts(have, got)
    assert have[0].color == "RED"
    assert have[1].color == ""
