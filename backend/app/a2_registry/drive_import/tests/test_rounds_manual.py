import xml.etree.ElementTree as ET

import pytest

from app.a2_registry.drive_import import manual_link, rounds
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.record import Record
from app.core.storage import local_db
from app.core.storage import work_db_more as store


@pytest.fixture(autouse=True)
def _tmp_db(tmp_path, monkeypatch):
    """임시 DB만 쓴다 — 실제 data/app.db에 가짜 실적이 들어가지 않게(KHS 12/04)."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    get_settings.cache_clear()
    local_db.migrate()
    yield
    get_settings.cache_clear()


def _xml(name: str | None) -> ET.Element:
    if name is None:
        return ET.fromstring("<r><tCnt>0</tCnt></r>")
    return ET.fromstring(f"<r><tCnt>1</tCnt><prnmStsz>{name}</prnmStsz></r>")


def test_round_names_until_empty():
    names = {1: "RICE COOKER(RC-1)", 2: "INNER POT(RC-1)", 3: "RICE COOKER(RC-2)"}
    got = rounds.round_names("2BB2023700000001", lambda n, r: _xml(names.get(r)))
    assert got == ["RICE COOKER(RC-1)", "INNER POT(RC-1)", "RICE COOKER(RC-2)"]


def test_link_round_models_adds_models_once():
    store.save_record(
        Record(record_no="202300000011", products=["RC-1"], ntfc_no="2BB2023700000011"), "A"
    )
    names = {1: "RICE COOKER(RC-1)", 2: "RICE COOKER(RC-2)"}
    out = rounds.link_round_models("A", fetch=lambda n, r: _xml(names.get(r)), find=lambda *_: None)
    assert out["added"] == {"202300000011": ["RC-2"]}
    rec = store.get_record("202300000011")[0]
    assert rec.products == ["RC-1", "RC-2"] and rec.evidence[-1].source == "UNIPASS"
    again = rounds.link_round_models(
        "A", fetch=lambda n, r: _xml(names.get(r)), find=lambda *_: None
    )
    assert again["checked"] == 0  # 한 번 조회한 실적은 건너뜀


def test_link_round_models_finds_notice_when_missing():
    store.save_record(Record(record_no="202300000012"), "A")
    out = rounds.link_round_models(
        "A",
        fetch=lambda n, r: _xml("POT(P-9)" if r == 1 else None),
        find=lambda no, pre: {"ntfc": "2BB2023700000012", "approved": "2023-05-01", "applied": ""},
    )
    rec = store.get_record("202300000012")[0]
    assert out["added"]["202300000012"] == ["P-9"]
    assert rec.ntfc_no == "2BB2023700000012" and rec.approved_on == "2023-05-01"


def test_manual_confirm_and_undo():
    store.save_record(Record(record_no="202300000013", products=["A-1"]), "A")
    rec = manual_link.confirm("A", "b-2", "202300000013")
    assert "B-2" in rec.products and rec.evidence[-1].source == "MANUAL"
    rec = manual_link.undo("A", "B-2", "202300000013")
    assert rec.products == ["A-1"] and not rec.evidence
    with pytest.raises(AppError):
        manual_link.confirm("A", "B-2", "209900000000")
