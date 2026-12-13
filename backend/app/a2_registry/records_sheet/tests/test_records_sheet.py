import io

import pytest
from openpyxl import load_workbook

from app.a2_registry.records_sheet import service as rs
from app.core.errors import AppError
from app.core.schema.record import Record, RecordUse, SamplePart


def _recs() -> list[Record]:
    return [
        Record(
            record_no="202600000001",
            factory_code="F001",
            factory_name="가상공장",
            materials=["폴리프로필렌", "금속제"],
            products=["M-1", "M-2"],
            approved_on="2026-01-02",
            expires_on="2031-01-02",
            uses=[RecordUse(model="M-1", kind="정밀")],
        ),
        Record(
            record_no="202000000002",
            status="만료",
            approved_on="2020-01-01",
            expires_on="2025-01-01",
        ),
    ]


def test_row_values_follow_headers():
    v = rs.row_values(_recs()[0])
    assert len(v) == len(rs.HEADERS)
    row = dict(zip(rs.HEADERS, v, strict=True))
    assert row["실적접수번호"] == "202600000001"
    assert row["제품명"] == "M-1, M-2"
    assert row["만료일"] == "2031-01-02"
    assert dict(zip(rs.HEADERS, rs.row_values(_recs()[1]), strict=True))["제품명"] == rs.NO_NAME


def test_lines_group_factory_then_material_newest_first(monkeypatch):
    monkeypatch.setattr(rs, "alias_values", lambda v: v)
    recs = [
        Record(
            record_no="1",
            factory_name="F",
            factory_code="C1",
            materials=["도자기제"],
            approved_on="2024-01-01",
        ),
        Record(
            record_no="2",
            factory_name="F",
            factory_code="C1",
            materials=["도자기제"],
            approved_on="2026-01-01",
        ),
        Record(
            record_no="3",
            factory_name="F",
            factory_code="C1",
            materials=["스테인레스"],
            approved_on="2025-01-01",
        ),
        Record(
            record_no="4",
            factory_name="G",
            factory_code="C2",
            materials=["도자기제"],
            spec_class="깊이 2.5cm 미만",
        ),
    ]
    ls = rs.lines(recs)
    kinds = [x["kind"] for x in ls]
    assert kinds == [
        "factory",
        "material",
        "header",
        "row",
        "row",
        "blank",
        "material",
        "header",
        "row",
        "blank",
        "factory",
        "material",
        "header",
        "row",
    ]
    assert ls[0]["text"] == "F (C1)"
    assert [x["record_no"] for x in ls if x["kind"] == "row"] == ["2", "1", "3", "4"]
    assert ls[11]["spec"] == "규격 구분: 깊이 2.5cm 미만"
    flat = rs.plain_rows(ls)
    assert all(len(r) == len(rs.HEADERS) for r in flat)
    assert flat[2] == rs.HEADERS


def test_to_change_lists_dates_and_readonly():
    assert rs.to_change("제품명", "A\nB, A") == {"products": ["A", "B"]}
    assert rs.to_change("제품명", rs.NO_NAME) == {"products": []}
    assert rs.to_change("승인일", "2024.05.06") == {"approved_on": "2024-05-06"}
    assert rs.to_change("승인일", "") == {"approved_on": None}
    assert rs.to_change("비고", " 메모 ") == {"memo": "메모"}
    with pytest.raises(AppError):
        rs.to_change("실적접수번호", "1")  # 실적의 열쇠
    with pytest.raises(AppError):
        rs.to_change("승인일", "언젠가")


def test_export_xlsx_grouped(monkeypatch):
    monkeypatch.setattr(rs, "_records", lambda sid: _recs())
    name, data = rs.export_xlsx("A")
    assert name.startswith("실적관리_A사_") and name.endswith(".xlsx")
    ws = load_workbook(io.BytesIO(data)).active
    vals = [[c.value for c in row] for row in ws.iter_rows()]
    assert rs.HEADERS in vals
    nos = [r[rs.HEADERS.index("실적접수번호")] for r in vals]
    assert "202600000001" in nos and "202000000002" in nos


def test_sync_without_folder_or_login(monkeypatch):
    monkeypatch.setattr(rs, "folder_id", lambda: "")
    assert rs.sync("A")["ok"] is False
    monkeypatch.setattr(rs, "folder_id", lambda: "root")
    monkeypatch.setattr(rs.google_auth, "headers", lambda: None)
    assert rs.sync("A")["ok"] is False


def _fake_google(monkeypatch, tmp_path, recs: list[Record]):
    """가짜 구글 시트 + 메모리 실적. → (시트 값 전체, 호출 기록, 저장 기록)"""
    calls: list[tuple[str, str]] = []
    sheet: list[list[str]] = []  # 시트에 지금 들어 있는 값(1행부터)
    saved: list[tuple[str, dict]] = []

    def fake_call(method, url, h, **kw):
        calls.append((method, url))
        if method == "PUT" and "/values/A1" in url:
            sheet[:] = [list(r) for r in kw["json"]["values"]]
            return {}
        if method == "GET" and url.endswith(f"/values/A{rs.TOP + 1}:ZZ"):
            return {"values": sheet[rs.TOP :]}
        if method == "POST" and url == rs.DRIVE_FILES:
            return {"id": "S1", "webViewLink": "u"}
        if method == "GET" and url == rs.DRIVE_FILES:
            return {"files": []}
        if method == "GET" and url == f"{rs.DRIVE_FILES}/S1":
            return {"id": "S1", "webViewLink": "u"}
        return {}

    def update(no, changes):
        saved.append((no, changes))
        for i, r in enumerate(recs):
            if r.record_no == no:
                recs[i] = r.model_copy(update=changes)

    from app.a1_history.fill import service as fill_service

    monkeypatch.setattr(fill_service, "fill", lambda sid: {"judged": 0})
    monkeypatch.setattr(rs, "folder_id", lambda: "root")
    monkeypatch.setattr(rs.google_auth, "headers", lambda: {"Authorization": "x"})
    monkeypatch.setattr(rs, "shipper_folder", lambda root, sid, h: "fA")
    monkeypatch.setattr(rs, "_records", lambda sid: list(recs))
    monkeypatch.setattr(rs.records, "update_record", update)
    monkeypatch.setattr(rs, "alias_values", lambda v: v)
    monkeypatch.setattr(rs, "_cache_path", lambda: tmp_path / "record_sheets.json")
    monkeypatch.setattr(rs, "_call", fake_call)
    return sheet, calls, saved


def _sheet_row(sheet: list[list[str]], no: str) -> list[str]:
    return next(r for r in sheet if len(r) > rs.ID_COL and r[rs.ID_COL].startswith(no + "|"))


def test_sync_always_rewrites(monkeypatch, tmp_path):
    sheet, calls, _ = _fake_google(monkeypatch, tmp_path, _recs())
    first = rs.sync("A")
    assert first["ok"] and first["rows"] == 2 and first["pulled"] == 0
    assert any(m == "PUT" for m, _ in calls)
    assert rs.two_way.ID_HEAD in sheet[rs.TOP + 2]  # 머리글 줄 맨 끝(숨긴 열)
    calls.clear()
    # 바뀐 값이 없어도 건너뛰지 않고 매번 다시 쓴다(HS 12/11) — id 없이 시트에 더한 줄은 남지 않는다
    sheet.append(["다른 PC 값"])
    assert rs.sync("A")["ok"]
    assert any(m == "PUT" for m, _ in calls)
    assert ["다른 PC 값"] not in sheet


def test_sheet_edit_goes_to_program(monkeypatch, tmp_path):
    """시트에서 고친 칸 → 프로그램 저장(양방향, HS 12/11). 고칠 수 없는 칸은 가져오지 않는다."""
    recs = _recs()
    sheet, _, saved = _fake_google(monkeypatch, tmp_path, recs)
    rs.sync("A")
    memo = rs.HEADERS.index("비고")
    row = _sheet_row(sheet, "202000000002")
    row[memo] = "시트 메모"
    row[rs.HEADERS.index("실적접수번호")] = "999"  # 고칠 수 없는 칸
    out = rs.sync("A")
    assert out["pulled"] == 1 and out["conflicts"] == 0
    assert saved == [("202000000002", {"memo": "시트 메모"})]
    assert next(r for r in recs if r.record_no == "202000000002").memo == "시트 메모"
    assert _sheet_row(sheet, "202000000002")[memo] == "시트 메모"  # 다시 쓴 시트에도 그대로
    assert rs.sync("A")["pulled"] == 0  # 한 번 가져온 값은 다시 가져오지 않는다


def test_both_changed_keeps_program(monkeypatch, tmp_path):
    recs = _recs()
    sheet, _, saved = _fake_google(monkeypatch, tmp_path, recs)
    rs.sync("A")
    memo = rs.HEADERS.index("비고")
    _sheet_row(sheet, "202000000002")[memo] = "시트 값"
    recs[1] = recs[1].model_copy(update={"memo": "프로그램 값"})
    out = rs.sync("A")
    assert out["pulled"] == 0 and out["conflicts"] == 1 and not saved
    assert _sheet_row(sheet, "202000000002")[memo] == "프로그램 값"


def test_sheet_read_fail_does_not_overwrite(monkeypatch, tmp_path):
    sheet, calls, _ = _fake_google(monkeypatch, tmp_path, _recs())
    rs.sync("A")

    def broken(method, url, h, **kw):
        if method == "GET" and "/values/" in url:
            raise AppError("google_error", "읽기 실패", 502)
        return {"id": "S1", "webViewLink": "u"}

    monkeypatch.setattr(rs, "_call", broken)
    out = rs.sync("A")
    assert out["ok"] is False and "읽지 못해" in out["reason"]


def test_expiry_edit_moves_approval(monkeypatch):
    monkeypatch.setattr(rs.get_settings(), "record_valid_years", 5, raising=False)
    assert rs.to_change("만료일", "2031-03-04") == {"approved_on": "2026-03-04"}
    assert rs.to_change("만료일", "") == {"approved_on": None}


def test_sample_part_edits():
    rec = Record(
        record_no="1",
        sample_parts=[
            SamplePart(material="도자기제", color="노랑"),
            SamplePart(material="도자기제", color="파랑"),
        ],
    )
    one = rs.to_change("검체 재질", "유리제", rec)["sample_parts"]
    assert [p.material for p in one] == ["유리제", "유리제"]
    assert [p.color for p in one] == ["노랑", "파랑"]  # 다른 칸은 그대로
    many = rs.to_change("색상", "흰색, 검정, 빨강", rec)["sample_parts"]
    assert [p.color for p in many] == ["흰색", "검정", "빨강"]
    assert rs.to_change("부품", "뚜껑", Record(record_no="2"))["sample_parts"][0].part == "뚜껑"


def test_need_marks_empty_check_columns(monkeypatch):
    monkeypatch.setattr(rs, "alias_values", lambda v: v)
    ls = rs.lines([Record(record_no="1", applied_on="2024-01-01")])
    row = next(x for x in ls if x["kind"] == "row")
    need = {rs.HEADERS[i] for i in row["need"]}
    assert need == {"검체 재질", "부품", "색상"}
    vals = rs.sheet_values(ls, "now")
    assert rs.NEED_TEXT in vals[-1]


def test_unit_tag_hidden_and_kept_on_edit():
    tag = "[단위 µg/cm2 | 납 8 | 카드뮴 0.7]"
    rec = Record(
        record_no="1", sample_parts=[SamplePart(material="유리제", part=f"바스켓 전면 {tag}")]
    )
    assert dict(zip(rs.HEADERS, rs.row_values(rec), strict=True))["부품"] == "바스켓 전면"
    got = rs.to_change("부품", "뚜껑", rec)["sample_parts"][0].part
    assert got == f"뚜껑 {tag}"


def test_export_lines_split_per_model_and_widths():
    rec = Record(record_no="202300000001", products=["MODEL-A", "MODEL-B"], applied_on="2023-01-01")
    out = [x for x in rs.lines([rec]) if x["kind"] == "row"]  # 화면도 모델별(HS 12/08)
    assert [x["values"][0] for x in out] == ["MODEL-A", "MODEL-B"]
    assert out[0]["values"][1:] == out[1]["values"][1:]
    w = rs.column_widths(rs.lines([rec], per_model=True))
    assert len(w) == len(rs.HEADERS)
    assert w[rs.HEADERS.index("실적접수번호")] >= len("202300000001")
    assert rs._text_width("가A") == 3


def test_part_column_hides_depth_text_but_keeps_it_stored():
    """부품 칸엔 부품 이름만(HS 12/08). 깊이 글자는 저장에 남겨 재질 구분 판단이 쓴다."""
    from app.a2_registry.records_sheet.service import _parts_change, part_name
    from app.core.schema.record import Record, SamplePart

    assert part_name("볼 *2.5cm이상") == "볼"
    assert part_name("BOWL (2.5 이상)") == "BOWL"
    assert part_name("접시 *2.5cm 미만") == "접시"
    assert part_name("(2.5cm 이상)") == ""
    assert part_name("바스켓 전면 [단위 µg/cm2 | 납 8]") == "바스켓 전면"
    assert part_name("계량컵") == "계량컵"
    rec = Record(
        record_no="1", sample_parts=[SamplePart(material="도자기제", part="볼 *2.5cm이상")]
    )
    got = _parts_change(rec, "part", "대접")["sample_parts"][0].part
    assert part_name(got) == "대접" and "2.5cm이상" in got


def test_soft_need_only_for_part_color_of_single_sample():
    """검체 1개의 빈 부품·색상 = 노랑(soft), 여러 검체의 빈 색상·빈 신청일 = 빨강(HS 12/08)."""
    from app.a2_registry.records_sheet.service import HEADERS, lines
    from app.core.schema.record import Record, SamplePart

    one = Record(
        record_no="1",
        factory_name="F",
        materials=["고무제"],
        sample_parts=[SamplePart(material="고무제")],
    )
    many = Record(
        record_no="2",
        factory_name="F",
        materials=["고무제"],
        sample_parts=[
            SamplePart(material="고무제", part="뚜껑"),
            SamplePart(material="고무제", part="패킹"),
        ],
    )
    rows = {x["record_no"]: x for x in lines([one, many]) if x["kind"] == "row"}
    h = HEADERS.index
    assert set(rows["1"]["soft"]) == {h("부품"), h("색상")} and h("신청일") in rows["1"]["need"]
    assert h("신청일") not in rows["1"]["soft"]
    assert (
        h("색상") in rows["2"]["need"] and h("색상") in rows["2"]["soft"]
    )  # 부품으로 구분됨 → 노랑
    same = Record(
        record_no="3",
        factory_name="F",
        materials=["나무제"],
        sample_parts=[SamplePart(material="나무제"), SamplePart(material="나무제")],
    )
    row = next(x for x in lines([same]) if x["kind"] == "row")
    assert row["soft"] == []  # 같은 검체 둘을 나눌 칸이 없음 → 빨강


def test_rows_split_by_model_then_sample_and_spec_bands():
    """모델별 → 모델 안 검체(부품)별 행, 규격 구분으로 묶음(HS 12/08)."""
    from app.core.schema.record import RecordUse, SamplePart

    rec = Record(
        record_no="202300000009",
        applied_on="2023-01-01",
        factory_name="F",
        materials=["고무제", "무착색유리제(가열조리용)"],
        products=["CAF-A", "CAF-B"],
        uses=[RecordUse(model="CAF-A", kind="정밀")],
        sample_parts=[
            SamplePart(material="고무제", part="받침"),
            SamplePart(material="무착색유리제(가열조리용)", part="바스켓 *2.5cm미만"),
        ],
    )
    rows = [x for x in rs.lines([rec]) if x["kind"] == "row"]
    h = rs.HEADERS.index
    assert [(x["values"][h("제품명")], x["values"][h("부품")]) for x in rows] == [
        ("CAF-A", "받침"),
        ("CAF-A", "바스켓"),
        ("CAF-B", ""),
    ]
    assert rows[2]["values"][h("비고")].startswith("서류검사 모델") and rows[2]["need"] == []
    bands = [x["spec"] for x in rs.lines([rec]) if x["kind"] == "material"]
    assert bands == ["규격 구분: 깊이 2.5cm 미만 / 가열조리용"]
    # 한 검체만 고치기
    ch = rs.to_change("색상", "검정", rec, sample=1, model="CAF-A")["sample_parts"]
    assert [p.color for p in ch] == ["", "검정"]
    ch = rs.to_change("부품", "뚜껑", rec, sample=-1, model="CAF-B")["sample_parts"]
    assert ch[-1].model == "CAF-B" and ch[-1].part == "뚜껑"
    ch = rs.to_change("제품명", "CAF-C", rec, sample=-1, model="CAF-B")
    assert ch["products"] == ["CAF-A", "CAF-C"]


def test_fix_materials_and_model_of():
    from app.a2_registry.records_sheet.fill import fix_materials, model_of

    known = {"고무제", "금속제(불소수지도장)", "스테인레스"}
    assert fix_materials(
        ["고무재", "고무제", "금속제(불수지도장)", "스테인리스", "금속제(도자기제)"], known
    ) == [
        "고무제",
        "금속제(불소수지도장)",
        "스테인레스",
        "금속제(도자기제)",
    ]
    assert model_of("전기보온밥솥(CRP-PW1085FD)") == "CRP-PW1085FD"
    assert model_of("(제품명 없음)") == ""


def test_split_variants_and_match_samples_by_color():
    # 쉼표 제품명은 색상·부품으로 검체와 짝지어질 때만 나눈다(HS 12/08). 가상 값만.
    assert rs.split_variants("RED, BLUE-BOWL SET") == ["RED-BOWL SET", "BLUE-BOWL SET"]
    assert rs.split_variants("TEST-01") == ["TEST-01"]
    rec = Record(
        record_no="TESTSPLIT01",
        products=["RED, COASTAL BLUE, GREEN-BOWL SET"],
        sample_parts=[
            SamplePart(part="", material="도자기제", color="COSTAL BLUE BOWL"),  # 한 글자 오타도 짝
            SamplePart(part="", material="도자기제", color="RED"),
        ],
    )
    got = dict(rs.model_samples(rec))
    assert got == {"RED-BOWL SET": [1], "COASTAL BLUE-BOWL SET": [0], "GREEN-BOWL SET": []}
    # 짝이 하나도 없으면(한글 색 이름 등) 세트일 수 있어 나누지 않는다
    rec2 = Record(
        record_no="TESTSPLIT02",
        products=["RED BOWL, BLUE BOWL"],
        sample_parts=[SamplePart(part="", material="도자기제", color="연분홍")],
    )
    assert dict(rs.model_samples(rec2)) == {"RED BOWL, BLUE BOWL": [0]}
    # 나눈 모델 이름을 고치면 합친 이름 대신 나눈 이름들로 저장
    ch = rs._model_change(rec, "GREEN-BOWL SET", "LIME-BOWL SET")
    assert ch["products"] == ["RED-BOWL SET", "COASTAL BLUE-BOWL SET", "LIME-BOWL SET"]


def test_empty_program_never_wipes_sheet(monkeypatch, tmp_path):
    """프로그램 실적이 0개인데 시트에 줄이 있으면 비우지 않는다(HS 12/13 배포 빈 DB가 시트를 비운 사고)."""
    recs = _recs()
    sheet, calls, _ = _fake_google(monkeypatch, tmp_path, recs)
    rs.sync("A")
    before = [list(r) for r in sheet]
    recs.clear()
    calls.clear()
    out = rs.sync("A")
    assert out["ok"] is False and "비우지" in out["reason"]
    assert not any(m == "PUT" or url.endswith(":clear") for m, url in calls)
    assert sheet == before


def test_vercel_never_writes_sheet(monkeypatch, tmp_path):
    from app.core import config

    _, calls, _ = _fake_google(monkeypatch, tmp_path, _recs())
    monkeypatch.setattr(config, "ON_VERCEL", True)
    out = rs.sync("A")
    assert out["ok"] is False and not calls
