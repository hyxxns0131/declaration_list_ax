from pathlib import Path

from app.a2_registry.drive_sync import service as ds
from app.a4_settings.drive_folders import service as folders
from app.core.errors import AppError


def _read_only(*args, **kwargs):
    raise AppError("read_only_drive", "읽기 전용", 409)


def test_folder_parts():
    d = {"kind": "수입신고서", "model": "ABC-1", "receipt_no": "202500000001"}
    assert ds.folder_parts("A", d) == ["서류 접수", "A사", "현품 사진 및 라벨", "ABC-1"]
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
    monkeypatch.setattr(
        folders, "place_reference_file", _read_only
    )  # 접수 드라이브 읽기 전용 → 예전 자리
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


def _new_layout(monkeypatch, tmp_path, results=None):
    monkeypatch.setattr(ds, "_seen_path", lambda: tmp_path / "seen.json")
    monkeypatch.setattr(ds.drive, "write_status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(
        ds.drive, "upload", lambda *a: (_ for _ in ()).throw(AssertionError("예전 자리"))
    )
    calls: list[tuple] = []

    def place(sid, kind, model, record, approved, name, data):
        calls.append((kind, model, record, approved, name))
        got = (results or {}).get(name)
        if got:
            return got
        return {
            "status": "saved",
            "path": f"C사/현품사진 및 한글표시 사항/x/{name}",
            "reason": "",
            "file_id": "f",
        }

    monkeypatch.setattr(folders, "place_reference_file", place)
    return calls


def test_new_layout_passes_document_values_and_saves_once(tmp_path, monkeypatch):
    from datetime import date

    calls = _new_layout(monkeypatch, tmp_path)
    (tmp_path / "d1_r.json").write_text('{"models": ["M1"]}', encoding="utf-8")
    cands = [
        {
            "kind": "시험성적서",
            "doc_id": "d1",
            "filename": "202600000001 시험성적서.json",
            "model": "M1",
            "receipt_no": "202600000001",
            "approved_on": "2026-12-01",
        }
    ]
    out = ds.save_upload("C1", cands, tmp_path)
    assert out["saved"] == 1 and out["ok"] and out["pending"] == []
    assert calls == [
        ("시험성적서", "M1", "202600000001", date(2026, 12, 1), "202600000001 시험성적서.json")
    ]
    assert ds.save_upload("C1", cands, tmp_path)["skipped"] == 1 and len(calls) == 1


def test_mixed_models_pending_without_placing(tmp_path, monkeypatch):
    calls = _new_layout(monkeypatch, tmp_path)
    (tmp_path / "d1_r.json").write_text('{"models": ["M1", "M2"]}', encoding="utf-8")
    cands = [
        {"kind": "시험성적서", "doc_id": "d1", "filename": "r.json", "receipt_no": "202600000001"}
    ]
    out = ds.save_upload("C1", cands, tmp_path)
    assert calls == [] and out["pending"] == [
        {"kind": "시험성적서", "reason": "시험성적서에 모델이 여러 개"}
    ]
    assert "자료 폴더 정리" in out["reason"]
    # 위치를 못 정한 서류는 기억하지 않아 다음 등록 때 다시 본다
    assert not (tmp_path / "seen.json").exists()


def test_conflict_and_folder_problem_are_failures(tmp_path, monkeypatch):
    conflict = {"status": "conflict", "path": "", "reason": "같은 이름의 다른 파일", "file_id": ""}
    _new_layout(monkeypatch, tmp_path, {"a.json": conflict})
    (tmp_path / "d1_a.json").write_text("{}", encoding="utf-8")
    cands = [{"kind": "수입신고서", "doc_id": "d1", "filename": "a.json", "model": "M1"}]
    out = ds.save_upload("C1", cands, tmp_path)
    assert not out["ok"] and out["failed"] == 1 and "같은 이름의 다른 파일" in out["reason"]

    def missing(*a, **k):
        raise AppError("shipper_folder_missing", "화주 폴더 없음", 409)

    monkeypatch.setattr(folders, "place_reference_file", missing)
    out = ds.save_upload("C1", cands, tmp_path)
    assert out["failed"] == 1 and "화주 폴더 없음" in out["reason"]


def test_unexpected_drive_error_does_not_break_commit(tmp_path, monkeypatch):
    _new_layout(monkeypatch, tmp_path)

    def broken(*a, **k):
        raise RuntimeError("drive")

    monkeypatch.setattr(folders, "place_reference_file", broken)
    (tmp_path / "d1_a.json").write_text("{}", encoding="utf-8")
    cands = [{"kind": "수입신고서", "doc_id": "d1", "filename": "a.json", "model": "M1"}]
    out = ds.save_upload("C1", cands, tmp_path)
    assert out["failed"] == 1 and "RuntimeError" in out["reason"]


def test_new_copies_use_record_names(tmp_path):
    p = tmp_path / "d1_원본 이름.JSON"
    p.write_text("{}", encoding="utf-8")
    c = {"kind": "수입신고서", "filename": "원본 이름.JSON", "receipt_no": "202600000001"}
    assert ds.drive_name(c, p) == "202600000001 수입신고서.json"
    t = {"kind": "시험성적서", "filename": "report.pdf", "receipt_no": "202600000001"}
    assert ds.drive_name(t, tmp_path / "d2_report.pdf") == "202600000001 시험성적서.pdf"
    # 실적번호가 없거나 12자리가 아니면 원래 이름(추측하지 않음)
    assert ds.drive_name({"kind": "수입신고서", "filename": "a.json"}, p) == "a.json"
    assert ds.drive_name({**c, "receipt_no": "123"}, p) == "원본 이름.JSON"


def test_renamed_copy_conflict_and_retry(tmp_path, monkeypatch):
    """같은 실적번호의 다른 서류가 이미 있으면(같은 새 이름) 덮지 않고 실패, 고친 뒤 다시 등록하면 그때 둔다."""
    conflict = {"status": "conflict", "path": "", "reason": "같은 이름의 다른 파일", "file_id": ""}
    calls = _new_layout(monkeypatch, tmp_path, {"202600000001 수입신고서.json": conflict})
    (tmp_path / "d1_x.json").write_text("{}", encoding="utf-8")
    cands = [
        {
            "kind": "수입신고서",
            "doc_id": "d1",
            "filename": "x.json",
            "model": "M1",
            "receipt_no": "202600000001",
        }
    ]
    out = ds.save_upload("C1", cands, tmp_path)
    assert out["failed"] == 1 and calls[-1][-1] == "202600000001 수입신고서.json"
    # 실패한 서류는 기억하지 않아 다시 시도된다
    monkeypatch.setattr(
        folders,
        "place_reference_file",
        lambda *a: {
            "status": "already",
            "path": "C사/x/202600000001 수입신고서.json",
            "reason": "",
            "file_id": "f",
        },
    )
    again = ds.save_upload("C1", cands, tmp_path)
    assert again["already"] == 1 and again["ok"]
