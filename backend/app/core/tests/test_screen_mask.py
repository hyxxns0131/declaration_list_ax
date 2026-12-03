"""화면으로 나가는 API 응답에 화주 정보가 없는지 (팀 규칙, HS 요청 11/30). 이름은 가상 값만 쓴다."""

import json

import pytest
from fastapi.testclient import TestClient

from app.core import masking

FAKE = ["Virtual Kitchen Trading Co., Ltd.", "가상상사", "VKT"]


def test_mask_screen_hides_names_contacts_and_keeps_pseudonyms():
    data = {
        "filename": "Virtual Kitchen Trading Co., Ltd. INVOICE.pdf",
        "lines": [{"description": "CONSIGNEE: 가상상사 TEL: +82-2-1234-5678"}],
        "note": "mail buyer@virtual.example / 사업자 123-45-67890 / FAX 02-123-4567",
        "label": "선적서류 공유 › A기업 / 1",
        "bl_no": "VBL2611001",
        "date": "2026-11-30",
        "word": "VKTX",  # 짧은 약칭은 낱말 전체가 같을 때만
        "n": 12.5,
    }
    out = masking.mask_screen(data, FAKE)
    text = json.dumps(out, ensure_ascii=False)
    for bad in ("Virtual Kitchen", "가상상사", "1234-5678", "buyer@", "123-45-67890", "123-4567"):
        assert bad not in text
    assert out["label"] == "선적서류 공유 › A사 / 1"  # 화면 표기는 A사·B사만(HS 결정 11/30)
    assert out["bl_no"] == "VBL2611001" and out["date"] == "2026-11-30"
    assert out["word"] == "VKTX" and out["n"] == 12.5
    assert "[화주]" in out["filename"]


def test_screen_names_skip_pseudonyms(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    (tmp_path / "mask_names.json").write_text(
        json.dumps({"A": ["A기업", "가상상사"]}, ensure_ascii=False), encoding="utf-8"
    )
    assert masking.screen_names() == ["가상상사"]
    get_settings.cache_clear()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    env = {
        "LOCAL_DB_PATH": str(tmp_path / "t.db"),
        "DATA_DIR": str(tmp_path / "data"),
        "AUTH_ENABLED": "false",
        "LLM_ENABLED": "false",
        "SUPABASE_URL": "",
        "SUPABASE_ANON_KEY": "",
        "GOOGLE_TOKEN_FILE": str(tmp_path / "no-token.json"),
    }
    for k, v in env.items():
        monkeypatch.setenv(k, v)
    from app.core.config import get_settings

    get_settings.cache_clear()
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "mask_names.json").write_text(
        json.dumps({"A": FAKE}, ensure_ascii=False), encoding="utf-8"
    )
    from app.main import app

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()


def test_reader_and_history_responses_have_no_mask_names(client):
    from app.core.schema.document import DocumentLine, ParsedDocument
    from app.core.storage import local_db

    doc = ParsedDocument(
        doc_id="d1",
        shipper_id="A",
        folder_id="f1",
        doc_type="CI",
        warnings=["수하인 Virtual Kitchen Trading Co., Ltd. 확인 필요"],
        lines=[DocumentLine(model="M1", description="for 가상상사 VKT")],
    )
    with local_db.transaction() as conn:
        conn.execute(
            "insert into documents(doc_id, shipper_id, folder_id, doc_type, filename, file_path,"
            " parsed) values ('d1', 'A', 'f1', 'CI', ?, 'uploads/A/f1/x.xlsx', ?)",
            ("가상상사_CI.xlsx", doc.model_dump_json()),
        )
    for path in ("/api/reader/shipments?shipper_id=A", "/api/reader/documents/d1"):
        r = client.get(path)
        assert r.status_code == 200, r.text
        for name in FAKE:
            assert name.lower() not in r.text.lower(), path
        assert "[화주]" in r.text


def test_original_viewer_never_serves_raw_excel(client):
    from app.core.config import get_settings
    from app.core.schema.document import ParsedDocument
    from app.core.storage import local_db

    base = get_settings().data_path
    (base / "uploads/A/f2").mkdir(parents=True)
    (base / "uploads/A/f2/ci.xlsx").write_bytes(b"PK raw excel")
    doc = ParsedDocument(doc_id="d2", shipper_id="A", folder_id="f2", doc_type="CI")
    with local_db.transaction() as conn:
        conn.execute(
            "insert into documents(doc_id, shipper_id, folder_id, doc_type, filename, file_path,"
            " parsed) values ('d2', 'A', 'f2', 'CI', 'ci.xlsx', 'uploads/A/f2/ci.xlsx', ?)",
            (doc.model_dump_json(),),
        )
    r = client.get("/api/reader/documents/d2/file")
    assert r.status_code == 403
    assert "원본 보기 제한" in r.json()["error"]["message"]
    assert b"PK raw excel" not in r.content


def test_db_import_endpoint_refuses_by_default(client):
    r = client.get("/api/reader/db/shipments?shipper_id=A")
    assert r.status_code == 409 and r.json()["error"]["code"] == "db_import_off"
    r = client.post("/api/reader/db/import", json={"shipper_id": "A", "keys": ["x"]})
    assert r.status_code == 409
    # 다른 Supabase 읽기(연결 상태 등)는 이 설정과 상관없다
    assert client.get("/api/core/connections").status_code == 200


@pytest.mark.parametrize("prefix", ["/api/judge", "/api/registry", "/api/settings", "/api/core"])
def test_every_screen_api_is_masked(client, prefix):
    """판단·등록·설정·연결 등 모든 화면 API 응답에 같은 가리기가 걸린다(HS 결정 11/30)."""
    from app.main import app

    path = f"{prefix}/_probe/x/y/z"
    app.router.add_api_route(
        path, lambda: {"maker": "가상상사 공장", "label": "A기업 / 1", "tel": "TEL 02-123-4567"}
    )
    try:
        body = client.get(path).json()
    finally:
        app.router.routes[:] = [r for r in app.router.routes if getattr(r, "path", "") != path]
    assert body == {"maker": "[화주] 공장", "label": "A사 / 1", "tel": "[화주]"}


def test_login_response_is_not_touched():
    from app.main import SCREEN_MASK_SKIP

    assert "/api/core/auth/login".startswith(SCREEN_MASK_SKIP)
