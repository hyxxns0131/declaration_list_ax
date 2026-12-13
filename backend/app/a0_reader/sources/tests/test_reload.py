"""배포 서버가 드라이브 서류를 한 단계씩 읽기(HS 12/13)."""

from app.a0_reader.sources import reload as rl
from app.core import config


def _setup(monkeypatch, tmp_path, folders):
    calls: list[str] = []

    class S:
        data_path = tmp_path

    monkeypatch.setattr(config, "ON_VERCEL", True)
    monkeypatch.setattr(rl, "get_settings", lambda: S())
    monkeypatch.setattr(rl.google_auth, "headers", lambda: {"Authorization": "x"})
    monkeypatch.setattr(rl.drive, "status", lambda: {"ok": True, "reason": ""})
    monkeypatch.setattr(rl, "_done_folders", lambda sid, h: (folders, ""))
    monkeypatch.setattr(rl, "_read_records", lambda sid: calls.append("records") or "실적 1건")
    monkeypatch.setattr(rl, "_read_shipment", lambda sid, f: calls.append(f["id"]) or "선적 건 2행")
    return calls


def test_steps_records_then_each_folder_once(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, [{"id": "f1", "name": "1"}, {"id": "f2", "name": "2"}])
    assert rl.status("A")["needed"] is True
    s = rl.step("A")
    assert (s["done"], s["total"], s["finished"]) == (1, 3, False)
    rl.step("A")
    s = rl.step("A")
    assert s["finished"] and not s["needed"]
    rl.step("A")  # 다 읽은 뒤에는 아무것도 안 함
    assert calls == ["records", "f1", "f2"]


def test_pc_never_reads(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, [{"id": "f1", "name": "1"}])
    monkeypatch.setattr(config, "ON_VERCEL", False)
    assert rl.status("A")["needed"] is False
    rl.step("A")
    assert calls == []


def test_no_drive_stops_without_reading(monkeypatch, tmp_path):
    calls = _setup(monkeypatch, tmp_path, [])
    monkeypatch.setattr(rl.google_auth, "headers", lambda: None)
    s = rl.step("A")
    assert s["needed"] is False and "드라이브" in s["reason"] and calls == []
