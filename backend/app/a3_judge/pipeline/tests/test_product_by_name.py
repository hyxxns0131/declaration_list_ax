"""수입신고서 찾기: 모델이 안 맞으면 영문 제품명으로(12/04 B사 — 검역이력 모델은 숫자 품목코드, 신고서 모델 칸은 영문 품명)."""

from app.a3_judge.pipeline.context import JudgeContext
from app.a3_judge.pipeline.judge_row import judge_row, product_for
from app.a4_settings.engine.service import merge_rules
from app.core.schema.history import C_MATERIAL, C_NAME_EN, HistoryRow

P_POT = {
    "model": "STAINLESS POT",
    "product_en": "STAINLESS POT",
    "receipt_no": "202400000501",
    "receipt_date": "2024-03-02",
    "materials": ["스테인레스"],
    "inspection_type": "정밀",
}
P_PAN = {
    "model": "FRYING PAN COATED",
    "product_en": "FRYING PAN",
    "receipt_no": "202400000602",
    "receipt_date": "2024-03-02",
    "materials": ["금속제(불소수지도장)"],
    "inspection_type": "정밀",
}


def _ctx(products: list[dict]) -> JudgeContext:
    return JudgeContext(
        settings=merge_rules({}, {}, "T"),
        history=[],
        products={p["model"].upper(): p for p in products},
    )


def _row(model: str, name_en: str) -> HistoryRow:
    r = HistoryRow(row_id="r1", shipper_id="T", model=model)
    r.set_ai(C_NAME_EN, name_en)
    return r


def test_same_model_first():
    ctx = _ctx([P_POT])
    ctx.products["12345678901234"] = P_PAN
    assert product_for(_row("12345678901234", "STAINLESS POT"), ctx) is P_PAN


def test_numeric_model_matches_by_english_name():
    ctx = _ctx([P_POT, P_PAN])
    assert product_for(_row("12345678901234", "Stainless-Pot"), ctx) is P_POT
    assert product_for(_row("12345678901234", "FRYING PAN 24CM"), ctx) is P_PAN  # 포함


def test_ambiguous_or_short_name_picks_nothing():
    two = dict(P_POT, model="STAINLESS POT LID", receipt_no="999", materials=["유리제"])
    assert product_for(_row("1", "STAINLESS POT LID AND STAINLESS POT"), _ctx([P_POT, two])) is None
    assert product_for(_row("1", "POT"), _ctx([P_POT])) is None


def test_material_filled_from_matched_decl():
    r = _row("12345678901234", "STAINLESS POT")
    r = judge_row(r, _ctx([P_POT]))
    assert "스테인레스" in r.text(C_MATERIAL)
    assert "자료 추가 필요" not in r.text(C_MATERIAL)


def test_korean_name_from_decl_not_code():
    """한글 제품명 칸에 숫자 품목코드만 있으면 수입신고서 한글명으로(12/04 B사)."""
    from app.core.schema.history import C_NAME_KO

    p = dict(P_POT, product_ko="식탁용 조리기구")
    r = _row("89850000409030", "STAINLESS POT")
    r.set_ai(C_NAME_KO, "89850000409030")
    past = _row("89850000409030", "STAINLESS POT")
    past.row_id = "old"
    past.set_ai(C_NAME_KO, "89850000409030")  # 예전 행도 코드만
    ctx = _ctx([p])
    ctx.history = [past]
    r = judge_row(r, ctx)
    assert r.text(C_NAME_KO) == "식탁용 조리기구"


def test_code_only_name_without_decl_asks_input():
    from app.core.schema.history import C_NAME_KO

    r = _row("89850000409030", "UNKNOWN THING")
    r.set_ai(C_NAME_KO, "89850000409030")
    r = judge_row(r, _ctx([]))
    assert r.text(C_NAME_KO) == "" and r.cells[C_NAME_KO].flag == "need_check"


def test_code_only_past_without_decl_not_copied():
    """같은 모델 이력이 있어도 이름이 숫자 코드뿐이면 옮겨 적지 않는다(12/04 화면 확인)."""
    from app.core.schema.history import C_NAME_KO

    r = _row("89850008519030", "SOMETHING ELSE")
    r.set_ai(C_NAME_KO, "89850008519030")
    past = _row("89850008519030", "SOMETHING ELSE")
    past.row_id = "old"
    past.set_ai(C_NAME_KO, "89850008519030")
    ctx = _ctx([])
    ctx.history = [past]
    r = judge_row(r, ctx)
    assert r.text(C_NAME_KO) == "" and r.cells[C_NAME_KO].flag == "need_check"


def test_word_overlap_stoneware():
    """CI 'STONEWARE DINNER SET WHITE' ↔ 신고서 모델 빈칸·품명 'STONEWARE (WHITE SET)' (12/04 B사 JSON)."""
    from app.core.schema.history import C_NAME_KO

    p = {
        "model": "",
        "product_en": "STONEWARE (WHITE SET)",
        "product_ko": "식탁용식기",
        "receipt_no": "",
        "receipt_date": "2022-07-25",
        "materials": ["도자기제"],
        "inspection_type": "정밀",
    }
    q = dict(p, product_en="GLASS CUP", product_ko="컵", materials=["유리제"])
    ctx = _ctx([])
    ctx.products = {"STONEWARE (WHITE SET)": p, "GLASS CUP": q}
    r = judge_row(_row("89850000409030", "STONEWARE DINNER SET WHITE 18PCS"), ctx)
    assert r.text(C_NAME_KO) == "식탁용식기"
    assert "도자기제" in r.text(C_MATERIAL)


def test_tie_same_content_ok_different_content_none():
    a = {
        "model": "STONEWARE WHITE",
        "product_ko": "식탁용식기",
        "materials": ["도자기제"],
        "receipt_date": "2022",
    }
    b = dict(a, model="STONEWARE BLUE", receipt_date="2023")
    ctx = _ctx([a, b])
    assert product_for(_row("1", "STONEWARE SET WHITE BLUE"), ctx) is b  # 내용 같음 → 최근 것
    c = dict(b, materials=["유리제"])
    assert product_for(_row("1", "STONEWARE SET WHITE BLUE"), _ctx([a, c])) is None


def test_manual_link_wins_and_fills_names():
    """담당자가 고른 연결이 먼저, 영문·한글 제품명도 신고서에서(12/04)."""
    from app.a3_judge.product_link.service import product_key
    from app.core.schema.history import C_NAME_KO

    p = dict(P_PAN, product_ko="식탁용 조리기구")
    ctx = _ctx([P_POT, p])
    ctx.product_links = {"89850000409030": product_key(p)}
    r = _row("89850000409030", "")
    r.set_ai(C_NAME_KO, "89850000409030")
    assert product_for(r, ctx) is p
    r = judge_row(r, ctx)
    assert r.text(C_NAME_KO) == "식탁용 조리기구"
    assert r.text(C_NAME_EN) == "FRYING PAN"


def test_link_store_roundtrip(tmp_path, monkeypatch):
    from app.a3_judge.product_link import service as s

    monkeypatch.setattr(s, "_path", lambda: tmp_path / "links.json")
    assert s.save_link("B", "8985abc", "202400000602") == {"8985ABC": "202400000602"}
    assert s.load_links("B") == {"8985ABC": "202400000602"}
    assert s.save_link("B", "8985abc", "") == {}


def test_match_by_record_no_in_row_or_past():
    """실적접수번호로 신고서 찾기(12/04): 같은 접수번호 신고서, 또는 그 실적의 인정 모델 이름."""
    from app.core.schema.history import C_RECORD
    from app.core.schema.record import Record

    ctx = _ctx([P_POT, P_PAN])
    r = _row("89850000409030", "SET OF 3 BABY RANGE")
    r.set_ai(C_RECORD, "202400000602 (2024.03.02)")
    assert product_for(r, ctx) is P_PAN

    ctx.records = [Record(record_no="202300009999", products=["STAINLESS POT"])]
    past = _row("89850000409030", "")
    past.row_id = "old"
    past.set_ai(C_RECORD, "202300009999 (2023.01.01)")
    ctx.history = [past]
    assert product_for(_row("89850000409030", "SET OF 3 BABY RANGE"), ctx) is P_POT


def test_paren_name_matches_tab2_model():
    """탭 2가 괄호 안 이름만 모델로 읽어도 맞춤(12/04): 'STONEWARE (WHITE SET)' ↔ 'WHITE SET'. 다른 제품도 같게."""
    white = {
        "model": "WHITE SET",
        "product_en": "WHITE SET",
        "receipt_no": "1",
        "receipt_date": "2024-01-01",
        "materials": ["도자기제"],
        "product_ko": "식탁용식기",
    }
    other = {
        "model": "STONEWARE BOWL",
        "product_en": "STONEWARE BOWL",
        "receipt_no": "2",
        "receipt_date": "2024-01-01",
        "materials": ["유리제"],
        "product_ko": "그릇",
    }
    blue = {
        "model": "COASTAL BLUE",
        "product_en": "COASTAL BLUE",
        "receipt_no": "3",
        "receipt_date": "2024-01-01",
        "materials": ["도자기제"],
        "product_ko": "접시",
    }
    ctx = _ctx([white, other, blue])
    assert product_for(_row("89850000409030", "STONEWARE (WHITE SET)"), ctx) is white
    assert product_for(_row("89850000409031", "STONEWARE (COASTAL BLUE)"), ctx) is blue


def test_paren_list_with_commas():
    """신고서 괄호 안에 쉼표로 여러 제품: 'STONEWARE (MIST GREY BOWL, SEA SALT BOWL)' ↔ 행 'SEA SALT BOWL'."""
    multi = {
        "model": "MIST GREY BOWL, SEA SALT BOWL",
        "product_en": "STONEWARE (MIST GREY BOWL, SEA SALT BOWL)",
        "receipt_no": "9",
        "receipt_date": "2024-01-01",
        "materials": ["도자기제"],
        "product_ko": "식탁용식기",
    }
    ctx = _ctx([multi, P_POT])
    assert product_for(_row("89850000409032", "STONEWARE (SEA SALT BOWL)"), ctx) is multi


def test_maker_from_decl_when_lookup_fails():
    """C/O가 있어도 공장 조회가 실패하면 짝 맞은 수입신고서 업소 코드(12/04)."""
    from app.a3_judge.pipeline.judge_row import _maker
    from app.core.schema.document import ParsedDocument
    from app.core.schema.history import C_MAKER

    co = ParsedDocument(
        doc_id="co1", shipper_id="T", folder_id="f", doc_type="CO", manufacturer_name="Maker Co"
    )
    ctx = _ctx([P_POT])
    ctx.docs = {"co1": co}
    ctx.factory_lookup = lambda _n: (None, "error")
    r = _row("89850000409030", "STAINLESS POT")
    r.source_doc_ids = ["co1"]
    _maker(r, None, ctx, dict(P_POT, maker_code="THAB1234", maker_name="Maker Co"))
    assert r.text(C_MAKER) == "Maker Co (THAB1234)"


def test_decl_maker_beats_shipping_doc_company():
    """제품명이 같은 탭 2 신고서가 있으면 그 제조사가 먼저 — 서류 회사는 수출자일 수 있음(LSY 결정 12/04)."""
    from app.a3_judge.pipeline.judge_row import _maker
    from app.core.schema.document import ParsedDocument
    from app.core.schema.history import C_MAKER

    co = ParsedDocument(
        doc_id="co1", shipper_id="T", folder_id="f", doc_type="CO", manufacturer_name="Exporter Co"
    )
    ctx = _ctx([P_POT])
    ctx.docs = {"co1": co}
    ctx.factory_lookup = lambda _n: (
        [{"code": "CNEX0001", "name": "Exporter Co", "address": "", "status": "정상"}],
        "mfds",
    )
    r = _row("89850000409030", "STAINLESS POT")
    r.source_doc_ids = ["co1"]
    _maker(r, None, ctx, dict(P_POT, maker_code="THAB1234", maker_name="Real Maker"))
    assert r.text(C_MAKER) == "Real Maker (THAB1234)"


P_BOWL = {
    "model": "CAMOMILLE/NUTMEG BABY",
    "product_en": "STONEWARE (CAMOMILLE/NUTMEG BABY)",
    "product_ko": "식탁용식기",
    "receipt_no": "202400000701",
    "receipt_date": "2024-03-02",
    "materials": ["도자기제"],
    "inspection_type": "정밀",
}
P_PLATE = {
    **P_BOWL,
    "model": "WHITE SET",
    "product_en": "STONEWARE (WHITE SET)",
    "receipt_no": "202400000702",
}


def test_item_code_from_shipping_decl_ocr_cut():
    """B사: 품목코드 → 선적서류 수입신고서 영문명(OCR로 왼쪽이 잘림) → 탭 2 제품."""
    ctx = _ctx([P_BOWL, P_PLATE])
    ctx.item_codes = {"89850000000001": {"name_en": "NEWARE (CAMOMILLE/NUTMEG BABY)"}}
    hit = product_for(_row("89850000000001", "BABY BOWL"), ctx)
    assert hit is not None and hit["receipt_no"] == "202400000701"
    assert "확인 필요" in hit["_match_note"]


def test_item_code_unknown_or_ambiguous_returns_none():
    ctx = _ctx([P_BOWL, P_PLATE])
    ctx.item_codes = {"89850000000002": {"name_en": ""}}
    assert product_for(_row("89850000000002", ""), ctx) is None
    assert product_for(_row("89850000000009", ""), ctx) is None


def test_item_code_note_in_evidence():
    ctx = _ctx([P_BOWL])
    ctx.item_codes = {
        "89850000000001": {"name_en": "STONEWARE (CAMOMILLE/NIJTMEG BABY)".replace("IJ", "U")}
    }
    r = judge_row(_row("89850000000001", ""), ctx)
    assert r.text(C_NAME_EN) == "STONEWARE (CAMOMILLE/NUTMEG BABY)"
    notes = " ".join(e.note for e in r.cells[C_NAME_EN].evidence)
    assert "품목코드" in notes


def test_item_code_inside_registry_korean_name():
    """B사 JSON: product_ko '주방용품 / 0095500040002' → 행 모델 0095500040002와 바로 연결(가상 값)."""
    p = {
        **P_BOWL,
        "model": "",
        "product_en": "10CM RECTANGULAR CUTTING",
        "product_ko": "주방용품 / 0095500040002",
        "receipt_no": "202400000801",
    }
    ctx = _ctx([P_BOWL])
    ctx.products["X"] = p
    hit = product_for(_row("0095500040002", ""), ctx)
    assert hit is not None and hit["receipt_no"] == "202400000801"
    assert "_match_note" not in hit


def test_record_factory_by_address_from_shipping_decl():
    """공장명이 가명이어도 선적서류 수입신고서 주소가 실적 주소와 같으면 그 실적(12/04). 가상 값."""
    from app.core.schema.history import C_RECORD
    from app.core.schema.record import Record

    ctx = _ctx([])
    ctx.records = [
        Record(
            record_no="202400000901",
            factory_code="TH000000001",
            factory_address="1 MOO 2 SAMPLE ROAD 10000 THAILAND",
            materials=["도자기제"],
            approved_on="2024-03-02",
        )
    ]
    ctx.item_codes = {
        "89850000000001": {"name_en": "", "factory_address": "1 Moo 2, Sample Road 10000 Thailand"}
    }
    from app.a3_judge.pipeline.judge_row import judge_row_detail
    from app.core.schema.fields import Field

    r = _row("89850000000001", "")
    r.cells[C_MATERIAL] = Field(final_value="도자기제")  # 담당자 확정 재질
    r, detail = judge_row_detail(r, ctx)
    assert r.text(C_RECORD).startswith("202400000901"), detail.get("record")


def test_korean_part_name_links_when_english_differs():
    """12/04 A사: 선적서류 'INNER POT (불소수지코팅)', 탭 2 신고서는 한글 '전기밥솥부속품(내솥)'만 → 한글 괄호 이름으로 연결(확인 필요)."""
    from app.core.schema.history import C_NAME_KO

    p_pot_ko = {
        "model": "",
        "product_ko": "전기밥솥부속품(내솥)",
        "product_en": "",
        "receipt_no": "202400000777",
        "materials": ["금속제(불소수지도장)"],
    }
    ctx = JudgeContext(
        settings=merge_rules({}, {}, "T"), history=[], products={"X": p_pot_ko, "Y": P_POT}
    )
    row = _row("", "INNER POT (불소수지코팅)")
    row.set_ai(C_NAME_KO, "내솥")
    got = product_for(row, ctx)
    assert got and got["receipt_no"] == "202400000777"
    assert "확인 필요" in got["_match_note"]


def test_korean_name_ambiguous_not_picked():
    from app.core.schema.history import C_NAME_KO

    a = {"model": "", "product_ko": "부속품(내솥)", "receipt_no": "1", "materials": ["가"]}
    b = {"model": "", "product_ko": "내솥", "receipt_no": "2", "materials": ["나"]}
    ctx = JudgeContext(settings=merge_rules({}, {}, "T"), history=[], products={"A": a, "B": b})
    row = _row("", "INNER POT")
    row.set_ai(C_NAME_KO, "내솥")
    assert product_for(row, ctx) is None


def test_model_in_record_folder_links_to_record_decl():
    """A사: 모델 폴더 이름이 실적 모델 목록에만 있고 신고서 JSON 모델 칸은 다름 → 그 실적번호 신고서(12/04)."""
    from app.core.schema.record import Record

    ctx = _ctx([P_POT])
    ctx.records = [Record(record_no="202400000501", products=["XYZ-A1234BK"])]
    assert product_for(_row("XYZ-A1234BK", "XYZ-A1234BK"), ctx) is P_POT
    assert product_for(_row("OTHER-9999", "OTHER-9999"), ctx) is None


def test_item_code_slash_names_match_per_color_decls():
    """12/07 B사: 선적서류 이름이 '/'로 여러 색을 묶고, 탭 2 신고서는 색마다 따로(가상 값)."""
    from app.a3_judge.pipeline.judge_row import slash_variants

    assert slash_variants("STONEWARE (MERINGUE/CAMOMILLE/NUTMEG BABY)") == [
        "MERINGUE",
        "CAMOMILLE",
        "NUTMEG",
    ]
    a = {
        **P_BOWL,
        "model": "MERINGUE BABY",
        "product_en": "STONEWARE (MERINGUE BABY)",
        "receipt_no": "1",
    }
    b = {
        **P_BOWL,
        "model": "CAMOMILLE BABY",
        "product_en": "STONEWARE (CAMOMILLE BABY)",
        "receipt_no": "2",
        "receipt_date": "2026-01-01",
    }
    ctx = _ctx([a, b, P_PLATE])
    ctx.item_codes = {"89850000000003": {"name_en": "STONEWARE (MERINGUE/CAMOMILLE/NUTMEG BABY)"}}
    hit = product_for(_row("89850000000003", "SET OF 6 BABY RANGE"), ctx)
    assert hit is not None and hit["receipt_no"] == "2"  # 재질·한글명 같음 → 최근 신고서
    c = {
        **b,
        "model": "CAMOMILLE BABY",
        "product_en": "STONEWARE (CAMOMILLE BABY)",
        "receipt_no": "3",
        "materials": ["유리제"],
    }
    ctx = _ctx([a, c])
    ctx.item_codes = {"89850000000003": {"name_en": "STONEWARE (MERINGUE/CAMOMILLE/NUTMEG BABY)"}}
    assert (
        product_for(_row("89850000000003", "SET OF 6 BABY RANGE"), ctx) is None
    )  # 재질 다르면 안 고름
