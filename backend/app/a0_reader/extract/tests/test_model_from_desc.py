from app.a0_reader.extract.service import DESC_MODEL_WARNING, fill_model_from_description
from app.core.schema.document import DocumentLine, ParsedDocument


def _doc(*descs: str) -> ParsedDocument:
    return ParsedDocument(
        doc_id="d", shipper_id="A", folder_id="f", doc_type="CI",
        lines=[DocumentLine(description=d) for d in descs],
    )


def test_fills_single_candidate():
    d = _doc("RICE COOKER CRP-R1095FGB", "INNER POT")
    assert fill_model_from_description(d) == 1
    assert d.lines[0].model == "CRP-R1095FGB"
    assert d.lines[1].model == ""
    assert d.sources["lines.model"] == "description"
    assert DESC_MODEL_WARNING in d.warnings


def test_skips_ambiguous_and_existing():
    d = _doc("SET AB-12345 CD-67890")
    d.lines.append(DocumentLine(model="X1", description="EF-11111"))
    assert fill_model_from_description(d) == 0
    assert d.lines[0].model == "" and d.lines[1].model == "X1"
    assert not d.warnings
