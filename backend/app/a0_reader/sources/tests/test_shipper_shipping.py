"""화주 폴더 › 선적서류 › 아무 이름 폴더 = 선적 1건, 가져오면 처리완료로 옮김(12/11). 드라이브는 가짜 함수만."""

from app.a0_reader.sources import service
from app.core.storage import drive

OWN = ("shipper", "A기업 › 선적서류", "SHIPDIR")
ITEMS = [
    {"root": "shipper", "folder_id": "F1", "path": ["아무이름"],
     "files": [{"id": "x1", "name": "CI.xlsx", "size": 1}]},
]  # fmt: skip


def _setup(monkeypatch, moved):
    monkeypatch.setattr(service, "shipper_shipping_root", lambda sid: OWN)
    monkeypatch.setattr(drive, "shipment_folders", lambda only=None: (ITEMS if only else [], ""))
    monkeypatch.setattr(service, "_imported_refs", lambda sid, src: {})
    monkeypatch.setattr(drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(drive, "files_in", lambda key: [{"id": "x1", "name": "CI.xlsx"}])
    monkeypatch.setattr(drive, "download_doc", lambda f: ("CI.xlsx", b"x"))
    monkeypatch.setattr(service.google_auth, "headers", lambda: {"a": "b"})
    monkeypatch.setattr(
        service,
        "import_files",
        lambda sid, src, label, got: {"status": "imported", "rows": 2, "label": label},
    )
    monkeypatch.setattr(service, "_summary", lambda results, src, sid: {"results": results})
    import app.a1_history.archive.service as arch

    def fake_move(sid, key, h):
        moved.append(key)
        return {"status": "moved", "reason": ""}

    monkeypatch.setattr(arch, "move_folder_done", fake_move)


def test_lists_any_named_folder_under_shipper_shipping(monkeypatch):
    _setup(monkeypatch, [])
    out = service.drive_shipments("A")
    assert [s["key"] for s in out["shipments"]] == ["F1"]
    assert out["shipments"][0]["label"] == "A기업 › 선적서류 › 아무이름"


def test_import_moves_folder_to_done(monkeypatch):
    moved: list[str] = []
    _setup(monkeypatch, moved)
    out = service.drive_import("A", ["F1"])
    assert moved == ["F1"]
    assert out["results"][0]["archived"] == "moved"


def test_folder_outside_shipper_not_moved(monkeypatch):
    moved: list[str] = []
    _setup(monkeypatch, moved)
    service.drive_import("A", ["OTHER"])
    assert moved == []
