"""드라이브 '현품 사진 및 라벨' → 등록. 가짜 드라이브(네트워크 없음), samples/registry/B 가상 JSON."""

from pathlib import Path

import pytest

from app.a2_registry.drive_import import service as di
from app.core.config import get_settings
from app.core.storage import drive, google_auth

SAMPLES = Path(__file__).resolve().parents[5] / "samples" / "registry" / "B"
F = drive.FOLDER_MIME


@pytest.fixture()
def fake(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("DRIVE_INBOX_FOLDER_ID", "ROOT")
    get_settings.cache_clear()
    from app.core.storage import local_db

    local_db.migrate()
    files = {p.name: p.read_bytes() for p in SAMPLES.glob("*.json")}
    tree = {
        "ROOT": [{"id": "SB", "name": "B기업", "mimeType": F}],
        "SB": [{"id": "DOCS", "name": "현품 사진 및 라벨", "mimeType": F}],
        "DOCS": [{"id": "R1", "name": "202400000501", "mimeType": F}],
        "R1": [{"id": n, "name": n, "mimeType": "application/json"} for n in files]
        + [{"id": "IMG", "name": "사진.jpg", "mimeType": "image/jpeg"}],
    }
    monkeypatch.setattr(drive, "status", lambda: {"ok": True})
    monkeypatch.setattr(google_auth, "headers", lambda: {"Authorization": "Bearer fake"})
    monkeypatch.setattr(drive, "list_children", lambda fid, h: tree.get(fid, []))
    monkeypatch.setattr(drive, "download_doc", lambda f: (f["name"], files[f["id"]]))
    yield files
    get_settings.cache_clear()


def test_imports_json_once(fake):
    out = di.import_from_drive("B", set())
    assert out["ok"] and out["found"] == len(fake) and out["new"] == len(fake)
    assert out["products"] >= 1
    import sqlite3

    db = sqlite3.connect(get_settings().path(get_settings().local_db_path))
    assert db.execute("select count(*) from products").fetchone()[0] == out["products"]
    assert db.execute("select count(*) from records").fetchone()[0] >= 1  # B사 시험성적서 → 실적
    again = di.import_from_drive("B", set())
    assert again["ok"] and again["new"] == 0  # 이미 가져온 파일은 다시 넣지 않음


def test_no_connection_reason(fake, monkeypatch):
    monkeypatch.setattr(google_auth, "headers", lambda: {})
    out = di.import_from_drive("B", set())
    assert not out["ok"] and "드라이브" in out["reason"]


def test_kind_by_name():
    assert di._kind("RC-100 수입신고서.json") == "수입신고서"
    assert di._kind("202400000501 시험성적서.pdf") == "시험성적서"
    assert di._kind("사진.jpg") is None


# --- A사: 모델 폴더 안 빈 폴더 '정밀 실적 {번호}{날짜}' (LSY 12/04) ---
def test_record_folder_name():
    assert di.record_folder("정밀 실적 202300233982 (2023.04.25)") == ("202300233982", "2023-04-25")
    assert di.record_folder("정밀실적 202300233982 20230425") == ("202300233982", "2023-04-25")
    assert di.record_folder("정밀 실적 202300233982") == ("202300233982", "")
    assert di.record_folder("RC-100") is None


def test_register_from_record_folder(fake, monkeypatch):
    import json

    decl = {
        "kind": "수입신고서",
        "data": {
            "receipt_no": "202600000009",
            "inspection_type": "서류",
            "product_en": "RICE COOKER (RC-9)",
            "product_ko": "전기밥솥(RC-9)",
            "materials": [{"code": "", "name": "스테인리스강"}],
            "maker_code": "CN000000001",
        },
    }
    tree = {
        "ROOT": [{"id": "SA", "name": "A기업", "mimeType": F}],
        "SA": [{"id": "DOCS", "name": "현품 사진 및 라벨", "mimeType": F}],
        "DOCS": [{"id": "M1", "name": "RC-9", "mimeType": F}],
        "M1": [
            {"id": "D1", "name": "수입신고서.json", "mimeType": "application/json"},
            {"id": "P1", "name": "정밀 실적 202300000077 (2023.04.25)", "mimeType": F},
            {"id": "P2", "name": "정밀 실적 202300000088", "mimeType": F},
        ],
    }
    body = json.dumps(decl, ensure_ascii=False).encode()
    monkeypatch.setattr(drive, "list_children", lambda fid, h: tree.get(fid, []))
    monkeypatch.setattr(drive, "download_doc", lambda f: (f["name"], body))
    monkeypatch.setattr(di.mfds_detail, "accepted_date", lambda no: "2023-05-01")
    out = di.import_from_drive("A", set())
    assert out["ok"] and out["doc_only"] == 1
    assert set(out["records"]) == {"202300000077", "202300000088"}
    from app.core.storage import work_db_more as store

    r1, _ = store.get_record("202300000077")
    assert r1.approved_on == "2023-04-25"  # 폴더 이름 날짜
    assert r1.materials == ["스테인리스강"] and r1.factory_code == "CN000000001"
    assert "RC-9" in r1.products and "확인 필요" in r1.memo
    r2, _ = store.get_record("202300000088")
    assert r2.approved_on == "2023-05-01"  # 이름에 날짜 없음 → 수입식품정보마루


def test_mfds_detail_parse():
    from app.a2_registry.drive_import import mfds_detail

    html = (
        "<table><tr><th>구분</th><td>기구또는용기.포장</td></tr>"
        "<tr><th>신고필증발급일자</th><td>2021-11-29</td></tr></table>"
    )
    f = mfds_detail.parse_detail(html)
    assert f["구분"] == "기구또는용기.포장" and f["신고필증발급일자"] == "2021-11-29"


def test_models_without_record(fake):
    """서류 신고만 있고 실적이 없는 모델만 '실적번호 확인 필요'(LSY 12/04)."""
    from app.a2_registry.drive_import import service as di
    from app.a2_registry.products.service import save_product
    from app.core.schema.record import Record
    from app.core.storage import work_db_more as store

    for model, kind in (("AAA-1", "서류"), ("BBB-2", "서류"), ("CCC-3", "정밀"), ("-", "서류")):
        save_product("A", {"model": model, "receipt_no": "202600000001", "inspection_type": kind})
    store.save_record(Record(record_no="202300000001", products=["AAA-1"]), "A")
    assert di.models_without_record("A") == ["BBB-2"]


def test_declarations_overview(fake):
    from app.a2_registry.drive_import import service as di
    from app.a2_registry.products.service import save_product
    from app.core.schema.record import Record
    from app.core.storage import work_db_more as store

    save_product(
        "A",
        {
            "model": "AAA-1",
            "receipt_no": "202600000001",
            "receipt_date": "2026-08-01",
            "inspection_type": "서류",
        },
    )
    save_product(
        "A",
        {
            "model": "BBB-2",
            "receipt_no": "202600000002",
            "receipt_date": "2026-08-02",
            "inspection_type": "서류",
        },
    )
    store.save_record(Record(record_no="202300000001", products=["AAA-1"]), "A")
    got = {d["model"]: d for d in di.declarations_overview("A")}
    assert (
        got["AAA-1"]["record_nos"] == ["202300000001"] and got["AAA-1"]["status"] == "실적 연결됨"
    )
    assert got["BBB-2"]["status"] == "확인 필요"


def test_overview_precise_decl_is_its_own_record(fake):
    """B사: 모델명 없는 정밀 신고서 + 같은 접수번호 실적 등록 → '실적'(추측 아님, 12/04). 가상 값."""
    from app.a2_registry.drive_import import service as di
    from app.a2_registry.products.service import save_product
    from app.core.schema.record import Record
    from app.core.storage import work_db_more as store

    save_product(
        "B",
        {
            "model": "",
            "product_en": "STONEWARE (WHITE SET)",
            "receipt_no": "202400000701",
            "receipt_date": "2024-03-02",
            "inspection_type": "정밀",
        },
    )
    store.save_record(Record(record_no="202400000701", products=["WHITE SET"]), "B")
    got = di.declarations_overview("B")[0]
    assert got["status"] == "실적" and got["record_nos"] == ["202400000701"]
    assert got["guess"] == ""


def test_history_sheet_records(fake):
    """검역 이력 공유본: 1번째 시트 = A사, V열 '{번호} (YYYY.MM.DD)' → 실적(LSY 12/04). 가상 값."""
    import io

    from openpyxl import Workbook

    from app.a2_registry.drive_import import history_sheet as hs
    from app.core.schema.history import C_MAKER, C_MATERIAL, C_NAME_KO, C_RECORD
    from app.core.storage import work_db_more as store

    wb = Workbook()
    ws = wb.active
    head = [""] * 22
    head[8], head[10], head[19], head[21] = C_MAKER, C_NAME_KO, C_MATERIAL, C_RECORD
    ws.append(head)
    row = [""] * 22
    row[8], row[10], row[19], row[21] = (
        "TEST CO (CN000000001)",
        "전기밥솥(AB-100)",
        "스테인리스, 폴리프로필렌",
        "202300000001 (2023.12.12)",
    )
    ws.append(row)
    ws.append([""] * 22)  # 빈 줄(신고건 경계)은 건너뜀
    row2 = list(row)
    row2[10] = "전기밥솥(AB-100) 부분품"
    ws.append(row2)
    wb.create_sheet("시트2")
    buf = io.BytesIO()
    wb.save(buf)
    items = hs.parse_rows(buf.getvalue(), "A")
    assert items[0]["record_no"] == "202300000001" and items[0]["approved_on"] == "2023-12-12"
    assert {k: items[0][k] for k in ("record_no", "approved_on", "model")} == {
        "record_no": "202300000001", "approved_on": "2023-12-12", "model": "AB-100"
    }  # fmt: skip
    assert hs.parse_rows(buf.getvalue(), "B") == []  # 3번째 시트 없음
    hs.register("A", items)
    rec, _ = store.get_record("202300000001")
    assert rec.approved_on == "2023-12-12"
    assert len(items) == 2 and items[1]["model"] == "AB-100"  # 부분품 줄도 같은 모델
    assert rec.products == ["AB-100"]
    assert not rec.factory_code and not rec.materials  # 재질·제조사는 안 읽음


def test_history_sheet_found_in_parent(monkeypatch):
    """시트가 '서류 접수 (공유본)' 폴더와 나란히(한 단계 위) 있어도 찾는다."""
    from app.a2_registry.drive_import import history_sheet as hs
    from app.core.storage import drive

    sheet = {"id": "S1", "name": "검역 이력 (공유본)", "mimeType": drive.SHEET_MIME}
    kids = {
        "INBOX": [],
        "TOP": [
            {"id": "INBOX", "name": "서류 접수 (공유본)", "mimeType": drive.FOLDER_MIME},
            sheet,
        ],
    }
    monkeypatch.setattr(drive, "list_children", lambda fid, h: kids.get(fid, []))

    class R:
        def raise_for_status(self):
            pass

        def json(self):
            return {"parents": ["TOP"]}

    monkeypatch.setattr(drive, "google_request", lambda *a, **k: R())
    assert hs.find_sheet("INBOX", {})["id"] == "S1"


def test_fill_blank_record_from_decl(fake):
    """검역 이력 공유본에서 번호만 온 실적 → 같은 모델 수입신고서로 제조업소·재질 채움(12/04)."""
    from app.a2_registry.drive_import import service as di
    from app.a2_registry.products.service import save_product
    from app.core.schema.record import Record
    from app.core.storage import work_db_more as store

    save_product("A", {"model": "AB-100", "receipt_no": "202600000001", "receipt_date": "2026-08-01",
                       "maker_code": "CN000000001", "materials": ["고무제", "스테인리스"]})  # fmt: skip
    store.save_record(
        Record(record_no="202300000001", products=["AB-100"], approved_on="2023-12-12"), "A"
    )
    store.save_record(
        Record(record_no="202300000002", products=["ZZ-9"]), "A"
    )  # 신고서 없음 → 그대로
    assert di.fill_from_decl("A") == ["202300000001"]
    rec, _ = store.get_record("202300000001")
    assert rec.factory_code == "CN000000001" and rec.materials == ["고무제", "스테인리스"]
    assert "확인 필요" in rec.memo


def test_sheet_skips_models_found_in_folder(fake, monkeypatch):
    """순서: 폴더에서 찾은 모델은 공유본 시트에서 다시 가져오지 않는다(12/04)."""
    from app.a2_registry.drive_import import history_sheet as hs

    items = [
        {"record_no": "202300000001", "approved_on": "2023-12-12", "model": "AB-100"},
        {"record_no": "202300000009", "approved_on": "2023-01-01", "model": "CD-200"},
    ]
    monkeypatch.setattr(hs, "find_sheet", lambda root, h: {"id": "S"})
    monkeypatch.setattr(hs.drive, "download_doc", lambda f: ("s.xlsx", b""))
    monkeypatch.setattr(hs, "parse_rows", lambda data, sid: items)
    nos, msg = hs.import_sheet("A", "ROOT", {}, {"AB-100"})
    assert nos == ["202300000009"] and "2줄 중" in msg


def test_sheet_cell_variants():
    """V열 모양이 조금 달라도 번호는 읽는다: 날짜 없음·줄바꿈·공백 (12/04)."""
    from app.a2_registry.drive_import.history_sheet import CELL_RE, model_key

    assert CELL_RE.search("202300233982").group(1) == "202300233982"
    m = CELL_RE.search("202300233982\n(2023.04.25)")
    assert m.group(2) == "2023" and m.group(4) == "25"
    assert model_key("ab 100") == model_key("AB-100")


def test_unmodeled_row_matched_by_english_name(fake, monkeypatch):
    """L열 '전기밥솥부속품(내솥)'(모델 코드 없음) → X열 영문 제품명 INNER POT으로 신고서와 연결(12/04)."""
    from app.a2_registry.drive_import import service as _svc

    monkeypatch.setattr(_svc, "USE_HISTORY_SHEET", True)
    import io

    from openpyxl import Workbook

    from app.a2_registry.drive_import import history_sheet as hs
    from app.a2_registry.drive_import import service as di
    from app.a2_registry.products.service import save_product
    from app.core.schema.history import C_NAME_EN, C_NAME_KO, C_RECORD

    wb = Workbook()
    ws = wb.active
    head = [""] * 24
    head[11], head[21], head[23] = C_NAME_KO, C_RECORD, C_NAME_EN
    ws.append(head)
    row = [""] * 24
    row[11], row[21], row[23] = "전기밥솥부속품(내솥)", "202300000005 (2023.05.05)", "Inner-Pot"
    ws.append(row)
    buf = io.BytesIO()
    wb.save(buf)
    items = hs.parse_rows(buf.getvalue(), "A")
    assert items[0]["model"] == "" and items[0]["name_en"] == "Inner-Pot"
    hs._save_raw("A", items)
    save_product("A", {"model": "", "product_en": "INNER POT", "receipt_no": "202600000003"})
    got = di.declarations_overview("A")[0]
    assert got["record_nos"] == ["202300000005"] and got["status"] == "실적 연결됨"
    assert got["sheet_value"] == "202300000005 (2023.05.05)"


def test_purge_removes_sheet_only_records(
    fake,
):  # 임시 DB(fake fixture) — 실제 data/app.db에 쓰지 않게
    from app.a2_registry.drive_import import history_sheet as hs
    from app.core.schema.fields import Evidence
    from app.core.schema.record import Record
    from app.core.storage import work_db_more as store

    sheet = Evidence(source="HISTORY", ref=hs.REF, note="")
    folder = Evidence(source="TEST_REPORT", ref="folder", note="")
    store.save_record(Record(record_no="900000000001", evidence=[sheet]), "A")
    store.save_record(Record(record_no="900000000002", evidence=[folder, sheet]), "A")
    assert hs.purge("A") == 1
    assert store.get_record("900000000001") is None
    kept = store.get_record("900000000002")[0]
    assert [e.ref for e in kept.evidence] == ["folder"]


def test_one_row_per_model_and_rule_guess():
    from app.a2_registry.drive_import.service import _guess, _one_per_model
    from app.core.schema.record import Record

    base = {
        "model": "M1",
        "inspection_type": "서류",
        "maker_code": "F1",
        "maker_address": "",
        "product_ko": "냄비",
        "materials": ["스테인리스"],
        "record_nos": [],
        "status": "확인 필요",
    }
    rows = _one_per_model(
        [
            {**base, "receipt_no": "202300000001", "receipt_date": "2023-01-01"},
            {**base, "receipt_no": "202500000002", "receipt_date": "2025-01-01"},
        ]
    )
    assert len(rows) == 1 and rows[0]["receipt_no"] == "202500000002"
    assert rows[0]["other_receipts"] == ["202300000001 (2023-01-01, 서류)"]
    rec = Record(
        record_no="202200000009",
        factory_code="F1",
        materials=["스테인리스", "PP"],
        product_names=["냄비"],
        approved_on="2022-06-01",
    )
    got = _guess(rows, [rec])[0]
    assert got["guess"].startswith("202200000009")


def test_photo_names_keep_record_number():
    """B사: 사진 폴더가 실적번호별이면 실적번호를 남긴다(12/04)."""
    from app.a2_registry.drive_import.service import _photo_names

    assert "202400000011" in _photo_names(("현품 사진 및 라벨", "202400000011"))
    assert "202400000012" in _photo_names(
        ("현품 사진 및 라벨", "정밀 실적 202400000012 (2024.05.01)")
    )
    assert "XYZ-1" in _photo_names(("현품 사진 및 라벨", "XYZ-1"))
