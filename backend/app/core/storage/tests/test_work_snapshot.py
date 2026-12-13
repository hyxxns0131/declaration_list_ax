"""작업 데이터 ↔ 드라이브(배포 서버가 이 PC 데이터를 보이게, HS 12/13)."""

import sqlite3

from app.core import config
from app.core.storage import work_snapshot as ws


def _make_db(path):
    c = sqlite3.connect(path)
    c.executescript(
        """
        create table schema_version (version integer not null);
        insert into schema_version values (6);
        create table records (record_no text primary key, body text);
        create index idx_rec on records(body);
        insert into records values ('202000000001', '{"a":1}');
        create table raw_files (path text, data blob);
        insert into raw_files values ('x', zeroblob(10));
        create table sessions (token_hash text);
        insert into sessions values ('secret');
        create table audit_log (action text);
        insert into audit_log values ('login');
        """
    )
    c.commit()
    c.close()


def test_build_keeps_work_tables_only_and_restore(tmp_path):
    db = tmp_path / "app.db"
    data = tmp_path / "data"
    data.mkdir()
    _make_db(db)
    (data / "shipper_settings.json").write_text('{"A": {}}', encoding="utf-8")
    (data / "token.json").write_text("secret", encoding="utf-8")
    (data / "mask_names.json").write_text("secret", encoding="utf-8")
    blob, fp = ws.build(db, data)
    assert fp and blob

    out_db = tmp_path / "vercel" / "app.db"
    out_data = tmp_path / "vercel" / "data"
    man = ws.restore(blob, out_db, out_data)
    assert set(man["tables"]) == {"schema_version", "records"}
    c = sqlite3.connect(out_db)
    names = {r[0] for r in c.execute("select name from sqlite_master")}
    assert {"records", "idx_rec", "schema_version"} <= names
    assert not names & {"raw_files", "sessions", "audit_log"}
    assert c.execute("select record_no from records").fetchall() == [("202000000001",)]
    c.close()
    assert (out_data / "shipper_settings.json").read_text(encoding="utf-8") == '{"A": {}}'
    assert not (out_data / "token.json").exists() and not (out_data / "mask_names.json").exists()


def test_fingerprint_changes_only_with_content(tmp_path):
    db = tmp_path / "app.db"
    data = tmp_path / "data"
    data.mkdir()
    _make_db(db)
    _, fp1 = ws.build(db, data)
    c = sqlite3.connect(db)
    c.execute("insert into sessions values ('another login')")  # 보내지 않는 표만 바뀜
    c.commit()
    _, fp2 = ws.build(db, data)
    c.execute("insert into records values ('202000000002', '{}')")
    c.commit()
    c.close()
    _, fp3 = ws.build(db, data)
    assert fp1 == fp2 != fp3


def test_restore_does_not_overwrite_existing_files(tmp_path):
    db = tmp_path / "app.db"
    data = tmp_path / "data"
    data.mkdir()
    _make_db(db)
    (data / "ai_choice.json").write_text("pc", encoding="utf-8")
    blob, _ = ws.build(db, data)
    out_data = tmp_path / "v" / "data"
    out_data.mkdir(parents=True)
    (out_data / "ai_choice.json").write_text("server", encoding="utf-8")
    ws.restore(blob, tmp_path / "v" / "app.db", out_data)
    assert (out_data / "ai_choice.json").read_text(encoding="utf-8") == "server"


def test_push_never_runs_on_vercel_and_pull_only_on_vercel(monkeypatch):
    monkeypatch.setattr(config, "ON_VERCEL", True)
    assert ws.push()["status"] == "skipped"
    monkeypatch.setattr(config, "ON_VERCEL", False)
    assert ws.pull_if_empty()["status"] == "skipped"


def test_pull_restores_once_when_db_missing(monkeypatch, tmp_path):
    src_db = tmp_path / "pc.db"
    data = tmp_path / "pcdata"
    data.mkdir()
    _make_db(src_db)
    blob, _ = ws.build(src_db, data)
    target = tmp_path / "tmp" / "app.db"
    calls = []

    def fake_pull(path):
        calls.append(path)
        ws.restore(blob, path, tmp_path / "tmp" / "data")
        return {"ok": True, "status": "restored"}

    monkeypatch.setattr(config, "ON_VERCEL", True)
    monkeypatch.setattr(ws, "_db_path", lambda: target)
    monkeypatch.setattr(ws, "_pull", fake_pull)
    ws._PULLED.discard(str(target))
    assert ws.pull_if_empty()["status"] == "restored"
    assert ws.pull_if_empty()["status"] == "skipped"  # 프로세스마다 한 번
    assert calls == [target] and target.exists()


def test_push_skips_when_unchanged(monkeypatch, tmp_path):
    db = tmp_path / "app.db"
    data = tmp_path / "data"
    data.mkdir()
    _make_db(db)
    sent = []

    class S:
        drive_write_folder_id = "root"
        local_db_path = str(db)
        data_path = data

        def path(self, v):
            from pathlib import Path

            return Path(v)

    class R:
        def raise_for_status(self):
            return None

        def json(self):
            return {"files": []}

    def fake_request(method, url, **kw):
        sent.append(method)
        return R()

    from app.core.storage import drive

    monkeypatch.setattr(config, "ON_VERCEL", False)
    monkeypatch.setattr(ws, "get_settings", lambda: S())
    monkeypatch.setattr(ws.google_auth, "headers", lambda: {"Authorization": "x"})
    monkeypatch.setattr(drive, "google_request", fake_request)
    assert ws.push()["status"] == "pushed"
    assert sent == ["GET", "POST"]  # 찾기 → 새로 만들기
    sent.clear()
    assert ws.push()["status"] == "same" and sent == []  # 바뀐 게 없으면 드라이브를 부르지 않음
