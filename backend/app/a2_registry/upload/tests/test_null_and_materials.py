"""기존 도구 JSON(null 칸) 등록, 실적 재질은 수입신고서 우선, 서류검사 건 수 (LSY 12/04). 가상 값만."""

import json

import pytest

from app.a2_registry.upload import service as up
from app.core.config import get_settings


@pytest.fixture()
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    from app.core.storage import local_db

    local_db.migrate()
    yield
    get_settings.cache_clear()


def _j(body: dict) -> bytes:
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


DECL_PRECISE = {
    "kind": "수입신고서",
    "data": {
        "receipt_no": "202100000001",
        "receipt_date": "2021-11-24",
        "accepted_date": "2021-11-29",
        "inspection_type": "정밀",
        "product_en": "OVENWARE (TEST-1)",
        "product_ko": "식탁용오븐웨어(TEST-1)",
        "materials": [{"code": "", "name": "도자기제"}, {"code": None, "name": "유리제"}],
        "maker_code": "TH000000001",
        "maker_name": None,
        "maker_address": None,
    },
}
DECL_DOC = {
    "kind": "수입신고서",
    "data": {**DECL_PRECISE["data"], "receipt_no": "202600000009", "inspection_type": "서류"},
}
REPORT = {
    "kind": "시험성적서",
    "data": {
        "receipt_no": "202100000001",
        "product_ko": "식탁용식기",
        "samples": [
            {
                "material": "도자기제",
                "part": None,
                "color": "SEA SALT",
                "remark": "검체(1) / SEA SALT",
            },
            {"material": "도자기제", "part": None, "color": None, "remark": "검체(1)"},
        ],
        "warnings": [],
    },
}


def test_null_fields_read():
    for body in (REPORT, DECL_PRECISE):
        rep = up.TestReport if body["kind"] == "시험성적서" else up.ImportDecl
        rep.model_validate(body["data"])  # null이 있어도 오류 없음


def test_register_records_and_doc_only(env):
    files = [
        ("202100000001 시험성적서.json", _j(REPORT)),  # 성적서가 먼저 와도
        ("수입신고서.json", _j(DECL_PRECISE)),
        ("서류 수입신고서.json", _j(DECL_DOC)),
        ("깨진 파일.json", b"[1, 2]"),
    ]
    body = up.create_upload("B", files, set())
    out = up.commit_upload(body["upload_id"], [])
    assert out["records"].count("202100000001") == 2  # 수입신고서 + 성적서가 같은 실적
    assert "202600000009" not in out["records"]
    assert out["doc_only"] == 1
    assert len(out["skipped"]) == 1  # 깨진 파일만 건너뜀, 나머지는 등록
    from app.core.storage import work_db_more as store

    rec, _ = store.get_record("202100000001")
    assert rec.materials == ["도자기제", "유리제"]  # 수입신고서 재질 우선
    assert rec.approved_on == "2021-11-29"
    assert len(rec.sample_parts) == 1 and rec.sample_parts[0].color == "SEA SALT"  # 빈 중복 검체 뺌


def test_sample_number_is_not_material(env):
    """B사 성적서: 재질 칸에 '검체(1)'만 있으면 재질로 쓰지 않고 수입신고서 재질을 쓴다(LSY 12/04)."""
    report = {
        "kind": "시험성적서",
        "data": {
            "receipt_no": "202400000777",
            "samples": [{"material": "검체(1)", "part": "", "color": "", "remark": ""}],
            "warnings": ["재질 대신 검체 번호로 적힌 비고 → 재질 확인 필요"],
        },
    }
    decl = {
        "kind": "수입신고서",
        "data": {**DECL_PRECISE["data"], "receipt_no": "202400000777"},
    }
    body = up.create_upload("B", [("성적서.json", _j(report))], set())
    cand = body["candidates"][0]
    assert cand["materials"] == []
    assert any("검체 번호" in w for w in cand["warnings"])  # 판독 경고 그대로
    assert cand["sample_parts"][0]["remark"] == "검체(1)"
    body2 = up.create_upload("B", [("성적서.json", _j(report)), ("신고서.json", _j(decl))], set())
    up.commit_upload(body2["upload_id"], [])
    from app.core.storage import work_db_more as store

    rec, _ = store.get_record("202400000777")
    assert rec.materials == ["도자기제", "유리제"]  # 검체(1)이 아니라 수입신고서 재질


@pytest.mark.parametrize("mat", ["검체(2)", "검체(2) 흰색", "검체 3", "검체"])
def test_any_sample_text_is_not_material(env, mat):
    """검체(2) 등 '검체'가 들어간 재질은 모두 빼고 수입신고서 재질을 쓴다(LSY 12/04)."""
    assert up.is_sample_no(mat)
    report = {
        "kind": "시험성적서",
        "data": {"receipt_no": "202400000888", "samples": [{"material": mat}], "warnings": []},
    }
    decl = {"kind": "수입신고서", "data": {**DECL_PRECISE["data"], "receipt_no": "202400000888"}}
    body = up.create_upload("B", [("성적서.json", _j(report)), ("신고서.json", _j(decl))], set())
    up.commit_upload(body["upload_id"], [])
    from app.core.storage import work_db_more as store

    rec, _ = store.get_record("202400000888")
    assert rec.materials == ["도자기제", "유리제"]


def test_report_only_material_needs_check(env):
    """수입신고서가 없으면 성적서 재질을 임시로 쓰고 '재질 확인 필요'를 붙인다. 신고서가 오면 메모가 빠진다."""
    body = up.create_upload("B", [("성적서.json", _j(REPORT))], set())
    up.commit_upload(body["upload_id"], [])
    from app.core.storage import work_db_more as store

    rec, _ = store.get_record("202100000001")
    assert rec.materials == ["도자기제"] and "재질 확인 필요" in rec.memo
    body2 = up.create_upload("B", [("신고서.json", _j(DECL_PRECISE))], set())
    up.commit_upload(body2["upload_id"], [])
    rec, _ = store.get_record("202100000001")
    assert rec.materials == ["도자기제", "유리제"] and "재질 확인 필요" not in rec.memo


SET_REPORT = {
    "kind": "시험성적서",
    "data": {
        "receipt_no": "",
        "product_ko": "식탁용식기",
        "samples": [
            {"material": "검체(1)", "part": "숟가락, 뚜껑", "color": "흰색(WHITE)", "remark": ""},
            {"material": "검체(1)", "part": "숟가락, 뚜껑", "color": "흰색", "remark": ""},
            {"material": "검체(1)", "part": "숟가락, 뚜껑", "color": "주황색(FLAME)", "remark": ""},
            {"material": "검체(1)", "part": "숟가락, 뚜껑", "color": "주황색", "remark": ""},
        ],
        "warnings": [],
    },
}


def test_set_report_colors_deduped():
    """세트 성적서: '흰색(WHITE)'·'흰색'은 1줄로, 부위(구성품) 칸은 그대로."""
    body_samples = up.dedupe_samples(up.TestReport.model_validate(SET_REPORT["data"]).samples)
    assert [s.color for s in body_samples] == ["흰색(WHITE)", "주황색(FLAME)"]
    assert body_samples[0].part == "숟가락, 뚜껑"


def test_empty_receipt_no_from_filename_or_folder(env):
    """접수번호 빈 성적서: 파일 이름 12자리 → 같은 폴더 정밀 수입신고서 번호."""
    b1 = up.create_upload("B", [("202100000001 시험성적서.json", _j(SET_REPORT))], set())
    assert b1["candidates"][0]["receipt_no"] == "202100000001"
    files = [
        ("시험성적서.json", _j(SET_REPORT)),
        ("수입신고서.json", _j(DECL_PRECISE)),
        ("서류.json", _j(DECL_DOC)),
    ]
    b2 = up.create_upload("B", files, set(), ["F1", "F1", "F1"])
    rep = b2["candidates"][0]
    assert rep["receipt_no"] == "202100000001"  # 서류 건(2026)이 아닌 정밀 건 번호
    assert "확인 필요" in rep["warnings"][0]
    b3 = up.create_upload("B", files, set(), ["F2", "F1", "F1"])  # 다른 폴더면 못 채움
    assert b3["candidates"][0]["receipt_no"] == ""


def test_test_report_replaces_folder_only_materials() -> None:
    """빈 '정밀 실적' 폴더로 만든 실적(근거 RULE뿐)은 담당자가 만든 시험성적서 JSON 재질로 바꾼다(12/07)."""
    from app.a2_registry.upload.models import Candidate
    from app.a2_registry.upload.service import _merge_record
    from app.core.schema.fields import Evidence
    from app.core.schema.record import Record

    rec = Record(record_no="R1", materials=["고무제", "스테인레스"])
    rec.evidence.append(Evidence(source="RULE", ref="drive-folder:R1", note="정밀 실적 폴더"))
    c = Candidate(cand_id="c", kind="시험성적서", filename="R1 시험성적서.json", receipt_no="R1",
                  materials=["고무제", "스테인레스", "알루미늄"])  # fmt: skip
    out = _merge_record(rec, c)
    assert "알루미늄" in out.materials


def test_test_report_keeps_import_decl_materials() -> None:
    """같은 접수번호 수입신고서 재질이 있으면 성적서로 바꾸지 않는다(기존 규칙 그대로)."""
    from app.a2_registry.upload.models import Candidate
    from app.a2_registry.upload.service import _merge_record
    from app.core.schema.fields import Evidence
    from app.core.schema.record import Record

    rec = Record(record_no="R2", materials=["고무제"])
    rec.evidence.append(Evidence(source="IMPORT_DECL", ref="d1", note="수입신고서"))
    c = Candidate(cand_id="c", kind="시험성적서", filename="R2 시험성적서.json", receipt_no="R2",
                  materials=["알루미늄"])  # fmt: skip
    assert _merge_record(rec, c).materials == ["고무제"]


def test_partial_test_report_keeps_folder_materials() -> None:
    """12/07: 성적서 JSON에 검체가 일부(유리)만 있어도 폴더 실적의 다른 재질은 남긴다(합집합)."""
    from app.a2_registry.upload.models import Candidate
    from app.a2_registry.upload.service import _merge_record
    from app.core.schema.fields import Evidence
    from app.core.schema.record import Record

    rec = Record(record_no="R3", materials=["고무제", "스테인레스"])
    rec.evidence.append(Evidence(source="RULE", ref="drive-folder:R3", note="정밀 실적 폴더"))
    c = Candidate(cand_id="c", kind="시험성적서", filename="R3 시험성적서.json", receipt_no="R3",
                  materials=["무착색유리제(가열조리용)"])  # fmt: skip
    assert _merge_record(rec, c).materials == ["고무제", "무착색유리제(가열조리용)", "스테인레스"]


def test_two_test_reports_merge_samples() -> None:
    """12/08: 같은 접수번호에 시험성적서, 시험성적서(1)이 있으면 검체를 덮어쓰지 않고 합친다(같은 줄은 한 번)."""
    from app.a2_registry.upload.models import Candidate, TestSample
    from app.a2_registry.upload.service import _merge_record

    def rep(name: str, *parts: tuple[str, str, str]) -> Candidate:
        return Candidate(cand_id=name, kind="시험성적서", filename=name, receipt_no="R9", doc_id=name,
                         sample_parts=[TestSample(material=m, part=p, color=col) for m, p, col in parts])  # fmt: skip

    rec = _merge_record(None, rep("R9 시험성적서.json", ("도자기제", "본체", "흰색")))
    rec = _merge_record(
        rec,
        rep(
            "R9 시험성적서(1).json", ("도자기제", "본체", "흰색"), ("폴리프로필렌", "뚜껑", "검정")
        ),
    )
    assert [(s.material, s.part) for s in rec.sample_parts] == [
        ("도자기제", "본체"),
        ("폴리프로필렌", "뚜껑"),
    ]
    assert len(rec.evidence) == 2


def test_resave_same_report_replaces_its_samples() -> None:
    """12/08: 같은 파일을 다시 저장하면 그 파일 검체만 새 값으로(다른 파일 검체는 그대로)."""
    from app.a2_registry.upload.models import Candidate, TestSample
    from app.a2_registry.upload.service import _merge_record

    def rep(name: str, *parts: tuple[str, str, str]) -> Candidate:
        return Candidate(cand_id=name, kind="시험성적서", filename=name, receipt_no="R8", doc_id=name,
                         sample_parts=[TestSample(material=m, part=p, color=col) for m, p, col in parts])  # fmt: skip

    by_file: dict = {}
    rec = _merge_record(None, rep("a.json", ("도자기제", "본체", "흰색")), by_file=by_file)
    rec = _merge_record(rec, rep("b.json", ("폴리프로필렌", "뚜껑", "검정")), by_file=by_file)
    rec = _merge_record(rec, rep("a.json", ("도자기제", "본체", "미색")), by_file=by_file)
    assert [(s.part, s.color) for s in rec.sample_parts] == [("본체", "미색"), ("뚜껑", "검정")]


def test_same_sample_written_two_ways_not_duplicated():
    """성적서 2개가 같은 검체를 'RED SPOON (2.5 미만)'과 부위 'SPOON (2.5 미만)'·색 'RED'로 적어도 1개로 둔다(12/08)."""
    from app.a2_registry.upload.service import _add_sample
    from app.core.schema.record import SamplePart

    out = [SamplePart(material="도자기제", part="RED SPOON (2.5 미만)")]
    _add_sample(out, SamplePart(material="도자기제", part="SPOON (2.5 미만)", color="RED"))
    _add_sample(out, SamplePart(material="도자기제", part="SPOON (2.5 미만)", color="BLUE"))
    assert len(out) == 2
    assert out[0].color == "RED"  # 빈 색만 채움


def test_reimport_keeps_samples_filled_from_db() -> None:
    """12/08 고침: 빈 칸 채우기(실적DB)로 넣은 부품·색상은 성적서를 처음 다시 가져와도 지우지 않는다."""
    from app.a2_registry.upload.models import Candidate, TestSample
    from app.a2_registry.upload.service import _merge_record
    from app.core.schema.record import Record, SamplePart

    rec = Record(
        record_no="R9", sample_parts=[SamplePart(material="도자기제", part="본체", color="흰색")]
    )
    c = Candidate(cand_id="a", kind="시험성적서", filename="a.json", receipt_no="R9", doc_id="a",
                  sample_parts=[TestSample(material="도자기제")])  # fmt: skip
    rec = _merge_record(rec, c, by_file={})
    assert ("본체", "흰색") in [(s.part, s.color) for s in rec.sample_parts]
