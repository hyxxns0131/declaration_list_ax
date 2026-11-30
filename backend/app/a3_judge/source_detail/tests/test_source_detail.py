from app.a3_judge.source_detail.service import import_decl_detail, report_detail, source_detail
from app.core.schema.record import Record, SamplePart


def test_import_decl_detail_lists_materials():
    out = import_decl_detail({"receipt_no": "R1", "materials": ["가", "나"], "model": "RC-100"})
    vals = {i["label"]: i["value"] for i in out["items"]}
    assert vals["재질"] == "가, 나" and vals["접수일"] == "-"


def test_report_detail_table():
    rec = Record(record_no="N1", sample_parts=[SamplePart(material="폴리프로필렌", part="뚜껑")])
    out = report_detail(rec)
    assert out["table"]["rows"] == [["폴리프로필렌", "뚜껑", "-"]]


def test_unknown_source():
    assert source_detail(None, "PHOTO", "x")["ok"] is False  # type: ignore[arg-type]
