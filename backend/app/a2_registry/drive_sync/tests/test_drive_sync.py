from pathlib import Path

from app.a2_registry.drive_sync import service as ds


def test_folder_parts():
    d = {"kind": "수입신고서", "model": "ABC-1", "receipt_no": "202500000001"}
    assert ds.folder_parts("A", d) == ["서류 접수", "A기업", "현품 사진 및 라벨", "ABC-1"]
    t = {"kind": "시험성적서", "model": "ABC-1", "receipt_no": "202500000001"}
    assert ds.folder_parts("B", t)[-1] == "202500000001"
    assert ds.folder_parts("A", {"kind": "수입신고서"})[-1] == "분류 필요"
    assert ds.folder_parts("A", {"kind": "수입신고서", "model": "A/B"})[-1] == "A_B"


def test_save_once_and_skip_drive_files(tmp_path, monkeypatch):
    monkeypatch.setattr(ds, "_seen_path", lambda: tmp_path / "seen.json")
    monkeypatch.setattr(ds.drive, "write_status", lambda: {"ok": True, "reason": ""})
    sent: list[list[str]] = []

    def fake_upload(local: Path, name: str, parts: list[str]) -> dict:
        sent.append(parts)
        return {"ok": True, "file_id": "f1"}

    monkeypatch.setattr(ds.drive, "upload", fake_upload)
    (tmp_path / "d1_a.pdf").write_bytes(b"x")
    cands = [
        {"kind": "수입신고서", "doc_id": "d1", "filename": "a.pdf", "model": "M1"},
        {"kind": "수입신고서", "doc_id": "d2", "filename": "b.json", "folder": "drivefolder"},
    ]
    out = ds.save_upload("A", cands, tmp_path)
    assert out["saved"] == 1 and out["skipped"] == 1 and sent[0][-1] == "M1"
    again = ds.save_upload("A", cands, tmp_path)
    assert again["saved"] == 0 and len(sent) == 1


def test_no_write_folder(monkeypatch):
    monkeypatch.setattr(ds.drive, "write_status", lambda: {"ok": False, "reason": "없음"})
    out = ds.save_upload("A", [{"doc_id": "d1"}], Path("."))
    assert not out["ok"] and out["reason"] == "없음"
