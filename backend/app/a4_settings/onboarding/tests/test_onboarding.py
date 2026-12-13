"""새 화주 AI 설정 추천 + 필수 질문 (설계 docs/notes/KHS/first_questions_logic_1212.md 9장). 담당: KHS
가상 서류만 쓴다(A사·B사·C사 가명). OpenAI는 부르지 않는다(call_structured를 바꿔 끼움)."""

import pytest

from app.a4_settings.onboarding import service as ob
from app.core.schema.document import DocumentLine, ParsedDocument


def _doc(t: str, lines: list[DocumentLine] | None = None) -> ParsedDocument:
    return ParsedDocument(
        doc_id=f"d-{t}", shipper_id="C", folder_id="f1", doc_type=t, lines=lines or []
    )


def _colored(n_color: int, n_plain: int, part: int = 0) -> list[DocumentLine]:
    out = [
        DocumentLine(model=f"M{i % 2}", color=["BLACK", "WHITE", "RED"][i % 3])
        for i in range(n_color)
    ]
    out += [DocumentLine(model=f"P{i}") for i in range(n_plain)]
    out += [DocumentLine(model=f"S{i}", is_part=True) for i in range(part)]
    return out


@pytest.fixture
def pending(monkeypatch):
    """새 화주처럼 모든 질문 키가 아직 미설정."""
    keys = {k for q in ob.questions_conf()["questions"] for k in q["keys"]} | set(
        ob.ai_keys(ob.questions_conf())
    )
    monkeypatch.setattr(ob, "unset_keys", lambda sid: sorted(keys))
    return keys


def _ai(monkeypatch, suggestions: list[dict] | None):
    calls: list[dict] = []

    def fake(name, version, inputs, schema, mask_names=None, images=None):
        calls.append({"name": name, "inputs": inputs, "mask_names": mask_names})
        return None if suggestions is None else schema.model_validate({"suggestions": suggestions})

    monkeypatch.setattr(ob, "call_structured", fake)
    return calls


def test_facts_counts_colors_parts_and_types():
    lines = [
        DocumentLine(model="M1", color="BLACK"),
        DocumentLine(model="M1", color="WHITE"),
        DocumentLine(model="M2", color="RED", outer_color="GRAY"),
        DocumentLine(model="S1", is_part=True),
    ]
    f = ob.facts([_doc("CI", lines), _doc("PL", lines[:2]), _doc("BL")])
    assert f["doc_types"] == ["BL", "CI", "PL"]
    assert f["line_source"] == "CI" and f["lines"] == 4
    assert f["color_lines"] == 3 and f["outer_color_lines"] == 1 and f["part_lines"] == 1
    assert f["multi_color_models"] == ["M1"]
    assert f["has_color"] and f["has_parts"] and not f["has_history"]


def test_unknown_key_and_bad_value_are_dropped():
    f = ob.facts([_doc("CI", _colored(4, 0))])
    out = ob.SuggestOut.model_validate(
        {
            "suggestions": [
                {"key": "no_such_rule", "value": True, "confidence": "high", "evidence": "x"},
                {"key": "group_by_color", "value": "yes", "confidence": "high", "evidence": "x"},
                {"key": "color_basis", "value": "안쪽", "confidence": "high", "evidence": "x"},
                {"key": "color_check", "value": True, "confidence": "high", "evidence": ""},
            ]
        }
    )
    assert ob.check(out, f) == {}


def test_color_rule_needs_color_lines():
    f = ob.facts([_doc("CI", _colored(1, 3))])  # 색상 줄 25% < 50%
    out = ob.SuggestOut.model_validate(
        {
            "suggestions": [
                {
                    "key": "group_by_color",
                    "value": True,
                    "confidence": "high",
                    "evidence": "CI COLOR",
                }
            ]
        }
    )
    assert ob.check(out, f) == {}


def test_low_confidence_goes_to_question_not_green(monkeypatch, pending):
    _ai(
        monkeypatch,
        [
            {
                "key": "group_by_color",
                "value": True,
                "confidence": "high",
                "evidence": "CI COLOR 4줄 중 4줄",
            },
            {
                "key": "color_basis",
                "value": "내색",
                "confidence": "low",
                "evidence": "색상 칸 하나뿐",
            },
        ],
    )
    ob.run("C", [_doc("CI", _colored(4, 0)), _doc("PL"), _doc("BL")], ["가상화주"])
    out = ob.first_setup("C")
    assert out["ai"]["group_by_color"]["value"] is True
    assert out["ai"]["required_docs"]["value"] == ["CI", "PL", "BL"]
    ids = {q["id"] for q in out["questions"]}
    assert "color" not in ids  # 초록으로 채움
    assert "color_basis" in ids  # 확신 낮음 → 카드
    q = next(q for q in out["questions"] if q["id"] == "color_basis")
    assert q["guess"]["value"] == "내색"


def test_spare_rules_are_capped_low(monkeypatch, pending):
    _ai(
        monkeypatch,
        [
            {
                "key": "merge_spare_parts",
                "value": True,
                "confidence": "high",
                "evidence": "SPARE PARTS 시트",
            }
        ],
    )
    ob.run("C", [_doc("CI", _colored(0, 2, part=2))], ["가상화주"])
    out = ob.first_setup("C")
    assert "merge_spare_parts" not in out["ai"]
    assert "spare" in {q["id"] for q in out["questions"]}


def test_always_asked_questions_even_if_ai_answers(monkeypatch, pending):
    # 폴더 검색 기준·사진 방식은 AI 추천 대상이 아님 → 추천이 와도 버리고 늘 카드
    _ai(
        monkeypatch,
        [{"key": "folder_search_basis", "value": "model", "confidence": "high", "evidence": "x"}],
    )
    ob.run("C", [_doc("CI", _colored(0, 2))], ["가상화주"])
    out = ob.first_setup("C")
    assert "folder_search_basis" not in out["ai"]
    ids = {q["id"] for q in out["questions"]}
    assert {"folder", "photo", "multi_record", "split_part", "max_rows"} <= ids


def test_ai_off_uses_code_facts_only(monkeypatch, pending):
    calls = _ai(monkeypatch, None)  # LLM 꺼짐·가릴 목록 없음 → None
    ob.run("C", [_doc("CI", _colored(0, 2)), _doc("BL")], ["가상화주"])
    out = ob.first_setup("C")
    assert out["ai_used"] is False
    assert set(out["ai"]) == {"required_docs"}
    assert calls  # 부르긴 했지만 None
    hidden = {h["id"] for h in out["hidden"]}
    assert {"color", "spare", "past_factory"} <= hidden  # 색상·부분품·이전 신고 없음


def test_shipper_name_is_passed_to_mask(monkeypatch, pending):
    calls = _ai(monkeypatch, [])
    ob.run("C", [_doc("CI", _colored(4, 0))], ["가상화주 주식회사"])
    assert calls[0]["mask_names"] == ["가상화주 주식회사"]
    assert calls[0]["name"] == "a4_settings/suggest_rules"
    # 설정 값·화주 id는 보내지 않는다: 규칙 목록은 키·이름·형식·선택지만
    assert all(set(r) == {"key", "label", "type", "options"} for r in calls[0]["inputs"]["rules"])


def test_answered_keys_drop_green_and_questions(monkeypatch, pending):
    _ai(
        monkeypatch,
        [{"key": "group_by_color", "value": True, "confidence": "high", "evidence": "CI COLOR"}],
    )
    ob.run("C", [_doc("CI", _colored(4, 0))], ["가상화주"])
    monkeypatch.setattr(ob, "unset_keys", lambda sid: [])  # 저장 뒤 = 모두 고름
    out = ob.first_setup("C")
    assert out["ai"] == {} and out["questions"] == []


def test_normal_shipper_has_no_ai_flow(pending):
    """HS 12/12: 일반 [화주 추가] 화주(AI로 시작 안 함)는 질문·초록·회색이 하나도 없다(화면 예전 그대로)."""
    out = ob.first_setup("C")
    assert out["ai_flow"] is False
    assert out["questions"] == [] and out["ai"] == {} and out["common"] == {}


def test_started_but_not_read_shows_only_retry(pending):
    ob.start("C")
    out = ob.first_setup("C")
    assert out["ai_flow"] is True and out["has_docs"] is False and out["questions"] == []


def test_first_docs_rejects_two_bls(monkeypatch):
    r, client, app = _client(monkeypatch)
    monkeypatch.setattr(r, "_bls", lambda files: {"BL1", "BL2"})
    try:
        res = client.post(
            "/api/settings/shippers/C/first-docs",
            files=[("files", ("a.xlsx", b"1")), ("files", ("b.pdf", b"2"))],
        )
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 422
    assert res.json()["error"]["code"] == "multi_bl"


def test_first_docs_flow_leaves_no_blank_rule(monkeypatch, pending):
    """HS 12/12: 서류로 시작한 화주는 AI 추천(초록)·질문 카드·공통 값(회색)으로 모든 미설정 규칙이 덮인다."""
    _ai(
        monkeypatch,
        [{"key": "group_by_color", "value": True, "confidence": "high", "evidence": "CI COLOR"}],
    )
    ob.run("C", [_doc("CI", _colored(4, 0)), _doc("BL")], ["가상화주"])
    out = ob.first_setup("C")
    asked = {k for q in out["questions"] for k in q["keys"]}
    covered = set(out["ai"]) | asked | set(out["common"])
    assert pending <= covered
    assert not (set(out["common"]) & (set(out["ai"]) | asked))
    assert out["common"]["merge_spare_parts"]["value"] is False  # 부분품 줄 없음 → 공통 값
    assert "부분품" in out["common"]["merge_spare_parts"]["evidence"]


def _client(monkeypatch):
    from fastapi.testclient import TestClient

    from app.a4_settings.onboarding import router as r
    from app.core.auth.deps import require_login
    from app.main import app

    monkeypatch.setattr(r.shippers, "get_shipper", lambda sid: {})
    app.dependency_overrides[require_login] = lambda: None
    return r, TestClient(app), app


def test_first_docs_saves_to_drive_first_then_reads_without_rows(monkeypatch, pending):
    """읽기(메모리, 행 만들기·규칙 검사 없음) → 읽은 B/L 번호 폴더로 드라이브 '선적서류/{B/L}' 저장 → AI 추천."""
    r, client, app = _client(monkeypatch)
    order: list[str] = []
    monkeypatch.setattr(r, "_bls", lambda files: set())  # 겉보기 검사로는 B/L을 못 찾아도
    ci = _doc("CI", _colored(0, 2))
    ci.bl_no = "BL-T1"  # 판독이 찾은 B/L 번호로 폴더를 만든다
    monkeypatch.setattr(r, "_entered_name", lambda sid: "")
    monkeypatch.setattr(
        r, "_copy_to_drive", lambda sid, bl, files: order.append(f"drive:{bl}") or {"ok": True}
    )
    monkeypatch.setattr(r, "_read_only", lambda sid, files: order.append("read") or [ci])
    _ai(monkeypatch, [])

    def no_rows(*a, **k):
        raise AssertionError("첫 서류 단계에서 검역 리스트 행을 만들면 안 됨")

    monkeypatch.setattr(r.sources, "import_files", no_rows)
    try:
        res = client.post(
            "/api/settings/shippers/C/first-docs", files=[("files", ("CI.xlsx", b"1"))]
        )
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 200, res.text
    assert order == ["read", "drive:BL-T1"]
    assert res.json()["setup"]["ai_flow"] is True
    assert ob.load("C")["folder"] == "BL-T1"


def test_first_import_waits_until_rules_are_set(monkeypatch, pending):
    from app.a4_settings.engine.service import SettingsIncomplete

    r, client, app = _client(monkeypatch)
    ob.run("C", [_doc("CI")], [], folder="BL-T1")

    def incomplete(sid):
        raise SettingsIncomplete(sid, ["sort_by"], ["정렬 기준"])

    monkeypatch.setattr(r, "get_rules", incomplete)
    try:
        res = client.post("/api/settings/shippers/C/first-import")
    finally:
        app.dependency_overrides.clear()
    assert res.json()["status"] == "incomplete"


def test_first_import_uses_drive_import_then_marks_done(monkeypatch, pending):
    """규칙이 다 정해지면 기존 '드라이브에서 가져오기'(읽기 → 검역 리스트 → 처리완료)를 그대로 부른다."""
    r, client, app = _client(monkeypatch)
    ob.run("C", [_doc("CI")], [], folder="BL-T1")
    monkeypatch.setattr(r, "get_rules", lambda sid: None)
    monkeypatch.setattr(r.drive_store, "status", lambda: {"ok": True})
    monkeypatch.setattr(r, "_drive_folder", lambda sid, folder: "fid1")
    called: list = []

    def fake_import(sid, keys, labels):
        called.append((keys, labels))
        return {
            "results": [{"status": "imported", "bl_no": "BL-T1", "rows": 3, "archived": "moved"}]
        }

    monkeypatch.setattr(r.sources, "drive_import", fake_import)
    try:
        res = client.post("/api/settings/shippers/C/first-import").json()
        again = client.post("/api/settings/shippers/C/first-import").json()
    finally:
        app.dependency_overrides.clear()
    assert called == [(["fid1"], {"fid1": "BL-T1"})]
    assert res["status"] == "done" and res["rows"] == 3 and res["archived"] == "moved"
    assert again["status"] == "already"  # 두 번 가져오지 않는다


def test_added_name_masked_for_ai_not_on_screen(tmp_path, monkeypatch):
    """새 화주 입력 이름: AI 전송 때 가리고, 화면 목록에서는 가리지 않는다('[화주]'로 보이지 않게)."""
    import json

    from app.core import mask_names, masking

    (masking.mask_file()).parent.mkdir(parents=True, exist_ok=True)
    masking.mask_file().write_text(
        json.dumps({"A": ["가상A기업"]}, ensure_ascii=False), encoding="utf-8"
    )
    mask_names.add("S0099", ["가상새화주"])
    assert "가상새화주" in masking.all_names()
    assert "가상새화주" not in masking.screen_names()
    assert masking.load_names() == {"A": ["가상A기업"]}


def test_reading_state_then_failure_reason(monkeypatch, pending):
    """읽는 중에는 reading=True(화면이 기다림), 실패하면 reading=False + 이유(다시 올리기 칸에 보임)."""
    ob.start("C")
    assert ob.first_setup("C")["reading"] is True
    r, client, app = _client(monkeypatch)
    monkeypatch.setattr(r, "_bls", lambda files: set())
    monkeypatch.setattr(r, "_entered_name", lambda sid: "")

    def boom(sid, files):
        raise RuntimeError("x")

    monkeypatch.setattr(r, "_read_only", boom)
    try:
        TestClient = type(client)
        res = TestClient(app, raise_server_exceptions=False).post(
            "/api/settings/shippers/C/first-docs", files=[("files", ("CI.xlsx", b"1"))]
        )
    finally:
        app.dependency_overrides.clear()
    assert res.status_code == 500
    out = ob.first_setup("C")
    assert out["reading"] is False and out["error"]
