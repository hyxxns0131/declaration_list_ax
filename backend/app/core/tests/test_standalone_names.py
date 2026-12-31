"""Supabase 없이 쓰는 PC(이관용 exe): 화면에서 등록한 화주명으로 가린 뒤에만 AI로 보낸다. 가짜 이름만 쓴다."""

import json

import pytest

from app.a0_reader.extract.service import NOT_MASKED_WARNING, extract_file
from app.core import llm, mask_names, masking


@pytest.fixture
def pc(monkeypatch, tmp_path):
    monkeypatch.setattr(masking, "mask_file", lambda: tmp_path / "mask_names.json")
    monkeypatch.setattr(mask_names, "mask_file", lambda: tmp_path / "mask_names.json")
    monkeypatch.setattr(masking, "standalone", lambda: True)
    monkeypatch.setattr(mask_names, "standalone", lambda: True)
    monkeypatch.setattr(llm, "ready", lambda: True)
    monkeypatch.setattr(llm, "_log", lambda *a, **k: None)
    sent: list[str] = []
    monkeypatch.setattr(llm, "_ask", lambda s, u, images=None: (sent.append(u) or "{}", {}))

    def register(status="active"):
        reg = {"shippers": {"S0003": {"shipper_name": "가상상사", "status": status}}}
        (tmp_path / "shipper_registry.json").write_text(json.dumps(reg), encoding="utf-8")

    return register, sent, tmp_path


def _invoice(tmp_path, buyer_rows):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    for row in [["COMMERCIAL INVOICE"], ["SHIPPER: VIRTUAL FACTORY CO., LTD"], *buyer_rows]:
        ws.append(row)
    ws.append(["DESCRIPTION", "AMOUNT"])
    ws.append(["BOWL", "TBD"])
    path = tmp_path / "CI.xlsx"
    wb.save(path)
    return path


def test_registered_name_allows_ai_only_when_standalone(pc, monkeypatch):
    register, _sent, _ = pc
    assert not llm.send_allowed()  # 등록한 화주가 없으면 막힘
    register("deleted")
    assert not llm.send_allowed()
    register()
    assert llm.send_allowed() and masking.all_names() == ["가상상사"]
    monkeypatch.setattr(masking, "standalone", lambda: False)
    assert not llm.send_allowed()  # Supabase를 쓰는 PC는 예전 그대로


def test_english_buyer_name_is_masked(pc):
    register, sent, tmp = pc
    register()
    path = _invoice(tmp, [["BUYER: GASANG TRADING CO., LTD"], ["REMARK GASANG TRADING"]])
    extract_file(path, "CI.xlsx", "S0003", "f1", masking.all_names())
    assert sent and all("GASANG" not in s.upper() for s in sent)
    assert any("VIRTUAL FACTORY" in s for s in sent)  # 제조사는 그대로
    assert any("GASANG" in n for n in masking.all_names())  # 뒤 단계에서도 가린다
    assert masking.screen_names() == []  # 화면에서는 가리지 않는다


def test_document_without_shipper_name_is_not_sent(pc):
    register, sent, tmp = pc
    register()
    doc = extract_file(_invoice(tmp, []), "CI.xlsx", "S0003", "f1", masking.all_names())
    assert sent == [] and NOT_MASKED_WARNING in doc.warnings


def test_labels_are_not_names():
    assert mask_names.party_names("CONSIGNEE\tNOTIFY PARTY\nBUYER: SAME AS CONSIGNEE") == []
