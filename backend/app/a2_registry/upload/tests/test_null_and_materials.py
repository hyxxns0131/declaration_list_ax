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
