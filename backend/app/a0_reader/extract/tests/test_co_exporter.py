"""생산자 칸 없는 원산지증명서(FORM AK 등) → 1번 칸 수출자를 제조사로(12/01 B사). 가상 값만."""

from app.a0_reader.extract import service
from app.a0_reader.extract.ai_read import AiDocument
from app.a0_reader.extract.grid_parse import co_exporter
from app.core.schema.document import ParsedDocument

FORM_AK = [
    "1. Goods consigned from (Exporter's business name, address, country)",
    "SAMPLE CERAMICWARE (THAILAND) CO., LTD.",
    "99 TEST TOWER 9TH FLOOR SAMPLE ROAD,",
    "BANGKOK 10400 THAILAND TEL : 020000000 FAX",
    "020000001 TAX ID : 0000000000000",
    "2. Goods consigned to (consignee's name, address, country)",
    "[화주]",
    "3. Means of transport and route (as far as known)",
    "ASEAN-KOREA FREE TRADE AREA",
    "FORM AK",
]


def test_exporter_from_box1_without_consignee():
    name, addr = co_exporter(FORM_AK)
    assert name == "SAMPLE CERAMICWARE (THAILAND) CO., LTD."
    assert addr.startswith("99 TEST TOWER 9TH FLOOR SAMPLE ROAD")
    assert "BANGKOK 10400 THAILAND" in addr
    assert "TEL" not in addr and "TAX" not in addr and "화주" not in addr


def test_form_with_producer_box_is_not_guessed():
    lines = [
        "1. Exporter",
        "SAMPLE TRADING LTD.",
        "2. Producer's name and address",
        "SAMPLE FACTORY",
    ]
    assert co_exporter(lines) == ("", "")


def test_no_box1_gives_empty():
    assert co_exporter(["CERTIFICATE OF ORIGIN", "FORM E"]) == ("", "")


def test_ai_exporter_basis_marks_source():
    doc = ParsedDocument(doc_id="d1", shipper_id="B", folder_id="f1", doc_type="CO")
    ai = AiDocument(
        manufacturer_name="SAMPLE CERAMICWARE CO., LTD.",
        manufacturer_address="BANGKOK",
        manufacturer_basis="exporter",
    )
    service._fill_from_ai(doc, ai, "llm:image")
    assert doc.manufacturer_name == "SAMPLE CERAMICWARE CO., LTD."
    assert service.CO_EXPORTER_NOTE in doc.sources["manufacturer_name"]
    assert not hasattr(doc, "manufacturer_basis") or "manufacturer_basis" not in doc.model_dump()
