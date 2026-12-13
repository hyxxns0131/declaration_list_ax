from app.a2_registry.law_watch import service as lw


def _body(*rows):
    return {"AdmRulSearch": {"admrul": list(rows)}}


def _row(seq, no, issued, name="기구 및 용기·포장의 기준 및 규격"):
    return {
        "행정규칙명": name,
        "행정규칙일련번호": seq,
        "발령번호": no,
        "발령일자": issued,
        "시행일자": issued,
        "제개정구분명": "일부개정",
    }


def test_parse_keeps_only_this_notice_newest_first_and_hides_oc():
    got = lw.parse(
        _body(
            _row("1", "2026-24", "20260327"),
            _row("2", "2026-72", "20261030"),
            _row("3", "x", "20261101", name="의료기관 사용 기구 및 물품 소독 지침"),
            _row("4", "2009-29", "20090513", name="기구 및 용기·포장의 기준·규격"),
        )
    )
    assert [x["no"] for x in got] == ["2026-72", "2026-24", "2009-29"]
    assert (
        got[0]["issued"] == "2026-10-30"
        and "OC" not in got[0]["url"]
        and "admRulSeq=2" in got[0]["url"]
    )


def test_first_load_alerts_newest_only_then_new_ones():
    data = {"items": []}
    fetched = lw.parse(_body(_row("1", "2026-24", "20260327"), _row("2", "2026-72", "20261030")))
    assert lw.merge(data, fetched, "t1") == 1
    v = lw.view(data)
    assert [x["no"] for x in v["unconfirmed"]] == ["2026-72"] and len(v["recent"]) == 2
    fetched = lw.parse(_body(_row("5", "2027-3", "20270115"), _row("2", "2026-72", "20261030")))
    assert lw.merge(data, fetched, "t2") == 1
    assert [x["no"] for x in lw.view(data)["unconfirmed"]] == ["2027-3", "2026-72"]


def test_confirm_removes_from_list_but_keeps_record(tmp_path, monkeypatch):
    monkeypatch.setattr(lw, "_path", lambda: tmp_path / "law_watch.json")
    data = {"items": [], "checked_at": "", "error": ""}
    lw.merge(data, lw.parse(_body(_row("2", "2026-72", "20261030"))), "t1")
    lw._store(data)
    v = lw.confirm("2")
    assert v["unconfirmed"] == [] and v["recent"][0]["confirmed_at"]
    assert lw.confirm("2", on=False)["unconfirmed"][0]["no"] == "2026-72"


def test_card_marks_our_material_and_lists_specs():
    from app.a2_registry.law_watch import summary as sm

    codex = [
        {
            "PC_KOR_NM": "고무제",
            "T_KOR_NM": "납",
            "FNPRT_ITM_NM": "",
            "SPEC_VAL": "1이하",
            "UNIT_NM": "mg/L",
            "SPEC_VAL_SUMUP": "(용출규격)1 이하",
            "SORC": "기구및용기포장공전(제2026-72호,20261030)",
        },
        {
            "PC_KOR_NM": "고무제",
            "T_KOR_NM": "납",
            "FNPRT_ITM_NM": "",
            "SPEC_VAL": "100이하",
            "UNIT_NM": "mg/kg",
            "SPEC_VAL_SUMUP": "(잔류규격)100 이하(단, 영·유아용 고무제는 10 이하)",
            "SORC": "기구및용기포장공전(제2026-72호,20261030)",
        },
        {
            "PC_KOR_NM": "고무제",
            "T_KOR_NM": "니트로사민류",
            "FNPRT_ITM_NM": "",
            "SPEC_VAL": "0.01이하",
            "UNIT_NM": "mg/kg",
            "SPEC_VAL_SUMUP": "니트로사민류("
            + "N-니트로소디메틸아민, " * 6
            + ")의 합 0.01 mg/kg 이하(영·유아용 고무제에 한함)",
            "SORC": "기구및용기포장공전(제2026-72호,20261030)",
        },
        {
            "PC_KOR_NM": "금속제",
            "T_KOR_NM": "납",
            "FNPRT_ITM_NM": "",
            "SPEC_VAL": "0.4이하",
            "UNIT_NM": "mg/L",
            "SPEC_VAL_SUMUP": "0.4 이하",
            "SORC": "기구및용기포장의기준및규격(제2022-97호)",
        },
    ]
    c = sm.card(
        "2026-72",
        "2026-10-30",
        codex,
        ["고무제", "금속제(불소수지도장)"],
        {},
        "영·유아용 고무제 기준 신설",
    )
    assert c["related"] and c["head"].startswith("🚨 우리 취급 재질 관련")
    assert c["target"] == "대상 재질: 고무제" and c["ours"] == "고무제"
    assert c["items"][0]["lines"] == [
        "납: (용출규격)1 이하 / (잔류규격)100 이하(단, 영·유아용 고무제는 10 이하)",
        "니트로사민류: 0.01 mg/kg 이하(영·유아용 고무제에 한함)",
    ]
    assert sm.categories("금속제(불소수지도장)", {"금속제", "불소수지", "고무제"}, {}) == [
        "금속제",
        "불소수지",
    ]
    assert (
        sm.main_text([["◇ 개정 이유", "  이유", "◇ 주요내용", "  가. 신설", "  나. 정비"]])
        == "가. 신설 나. 정비"
    )
