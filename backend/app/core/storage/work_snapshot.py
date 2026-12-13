"""프로그램 작업 데이터 ↔ 구글 드라이브 (배포 서버가 이 PC와 같은 데이터를 보이게, HS 요청 12/13). 담당: KHS [신규]

왜: 프로그램은 드라이브의 서류(선적서류·처리완료·수입신고필증·성적서·현품사진)를 읽어 값을 만들고, 그 결과를
   로컬 DB(data/app.db)에 둔다. 배포(Vercel) 서버는 켜질 때마다 빈 DB(/tmp)로 시작해서 아무것도 안 보였다.
   서버리스에서 서류를 처음부터 다시 읽으면 함수 시간 제한에 걸리고(서류마다 OpenAI 판독), 켜질 때마다 AI 비용이
   들고, 담당자가 고른 값(final_value)은 서류에 없어 사라진다.
어떻게:
- 이 PC(배포 아님): 서류를 읽은 결과(작업 표 + 화주 설정 파일)를 묶어 결과물 드라이브(DRIVE_WRITE_FOLDER_ID) 맨 위
  '(AX 연습용) 프로그램 작업 데이터.zip' 한 파일로 올린다. 바뀐 게 있을 때만, 같은 파일을 덮어쓴다(새 파일을 늘리지 않음).
- 배포 서버: DB가 아직 없을 때(켜진 직후) 그 파일을 받아 DB와 설정 파일을 채운다. 드라이브는 읽기만 한다.
- 넣지 않는 것: 로그인 세션·로그인 실패·감사 기록, SAMC_DATA 원본(raw_*), 예전 표(legacy_*), 구글 토큰,
  화주 실명 목록(mask_names), 시트 기억 값(배포는 시트에 쓰지 않음).
- 실패해도 프로그램은 그대로 동작한다(올리기 실패 → 다음에 다시, 받기 실패 → 빈 DB).
"""

import hashlib
import io
import json
import logging
import sqlite3
import tempfile
import threading
import zipfile
from datetime import UTC, datetime
from pathlib import Path

import httpx

from app.core import config
from app.core.config import get_settings
from app.core.storage import google_auth

log = logging.getLogger(__name__)

API = "https://www.googleapis.com/drive/v3/files"
UPLOAD_API = "https://www.googleapis.com/upload/drive/v3/files"
FILE_NAME = "프로그램 작업 데이터.zip"  # 실제 이름은 drive.practice_name으로 '(AX 연습용) ' 접두어
DB_ENTRY = "app.db"
MANIFEST = "manifest.json"
STATE_FILE = "work_snapshot.json"  # 이 PC: 마지막으로 올린 내용 지문
# 배포 서버로 보내지 않는 표(접두어 또는 이름)
SKIP_TABLES = ("raw_", "legacy_")
SKIP_TABLE_NAMES = {"sessions", "login_failures", "audit_log", "sqlite_sequence"}
# 함께 보내는 DATA_DIR 파일(화주 설정·폴더 연결·판단 기억). 토큰·화주 실명·시트 기억 값은 넣지 않는다
DATA_FILES = (
    "shipper_registry.json",
    "shipper_settings.json",
    "shipper_drive_folders.json",
    "rule_periods.jsonl",
    "ai_choice.json",
    "judge_state.json",
    "judge_product_links.json",
    "item_sheets.json",
    "law_watch.json",
    "registry_drive_import.json",
    "registry_photo_models.json",
    "registry_photo_specs.json",
    "registry_fp.json",
    "spec_split_off.json",
)

_PULL_LOCK = threading.Lock()
_PULLED: set[str] = set()  # 이 프로세스에서 받기를 해 본 DB 경로(성공·실패 모두, 한 번만)


def _skip(table: str) -> bool:
    return table in SKIP_TABLE_NAMES or table.startswith(SKIP_TABLES)


def _db_path() -> Path:
    s = get_settings()
    return s.path(s.local_db_path)


# ── 묶기 (이 PC) ─────────────────────────────────────────────────────


def build(db_path: Path | None = None, data_dir: Path | None = None) -> tuple[bytes, str]:
    """→ (zip 바이트, 내용 지문). 작업 표만 남긴 DB 사본 + 설정 파일."""
    db_path = db_path or _db_path()
    data_dir = data_dir or get_settings().data_path
    counts: dict[str, int] = {}
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / DB_ENTRY
        # 원본 DB(SAMC_DATA 원본 표 때문에 큼)를 통째로 복사하지 않고, 작업 표만 새 DB에 옮긴다
        conn = sqlite3.connect(copy)
        try:
            conn.execute("attach database ? as src", (str(db_path),))
            schema = conn.execute(
                "select type, name, tbl_name, sql from src.sqlite_master"
                " where sql is not null and name not like 'sqlite_%'"
            ).fetchall()
            tables = [n for t, n, _, _ in schema if t == "table" and not _skip(n)]
            for t, _n, tbl, sql in schema:
                if t == "table" and tbl in tables:
                    conn.execute(sql)
            digest = hashlib.sha256()
            for t in sorted(tables):
                conn.execute(f'insert into main."{t}" select * from src."{t}"')
                counts[t] = conn.execute(f'select count(*) from main."{t}"').fetchone()[0]
                # 내용 지문: 표마다 모든 행(정렬)을 해시 → 바뀐 게 없으면 올리지 않는다
                digest.update(t.encode())
                for row in sorted(
                    repr(tuple(r)) for r in conn.execute(f'select * from main."{t}"')
                ):
                    digest.update(row.encode())
            for t, _n, tbl, sql in schema:
                if t in ("index", "trigger") and tbl in tables:
                    conn.execute(sql)
            conn.commit()
            conn.execute("detach database src")
        finally:
            conn.close()
        files = {n: (data_dir / n).read_bytes() for n in DATA_FILES if (data_dir / n).is_file()}
        for n in sorted(files):
            digest.update(n.encode() + files[n])
        fp = digest.hexdigest()
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, DB_ENTRY)
            for n, b in files.items():
                z.writestr(f"data/{n}", b)
            z.writestr(
                MANIFEST,
                json.dumps(
                    {
                        "at": datetime.now(UTC).isoformat(),
                        "tables": counts,
                        "files": sorted(files),
                        "fp": fp,
                    },
                    ensure_ascii=False,
                ),
            )
    return buf.getvalue(), fp


# ── 드라이브 ─────────────────────────────────────────────────────────


def _file_name() -> str:
    from app.core.storage import drive

    return drive.practice_name(FILE_NAME)


def _find(root: str, h: dict[str, str]) -> dict | None:
    from app.core.storage import drive

    safe = _file_name().replace("'", "\\'")
    r = drive.google_request(
        "GET",
        API,
        params={
            "q": f"name = '{safe}' and '{root}' in parents and trashed = false",
            "fields": "files(id,modifiedTime)",
            "orderBy": "modifiedTime desc",
            **drive.ALL_DRIVES,
        },
        headers=h,
        timeout=30,
    )
    r.raise_for_status()
    files = r.json().get("files", [])
    return files[0] if files else None


def _state() -> dict:
    p = get_settings().data_path / STATE_FILE
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def push(force: bool = False) -> dict:
    """이 PC → 드라이브. {ok, status: pushed·same·skipped, reason}. 배포 서버에서는 하지 않는다."""
    if config.ON_VERCEL:
        return {"ok": False, "status": "skipped", "reason": "배포 서버는 올리지 않음"}
    root = get_settings().drive_write_folder_id
    if not root:
        return {"ok": False, "status": "skipped", "reason": "DRIVE_WRITE_FOLDER_ID 없음"}
    if not _db_path().exists():
        return {"ok": False, "status": "skipped", "reason": "DB 없음"}
    h = google_auth.headers()
    if not h:
        return {"ok": False, "status": "skipped", "reason": "구글 로그인 필요"}
    data, fp = build()
    if not force and _state().get("fp") == fp:
        return {"ok": True, "status": "same", "reason": ""}
    from app.core.storage import drive

    try:
        found = _find(root, h)
        if found:  # 같은 파일 내용만 바꾼다(드라이브에 파일이 쌓이지 않게)
            r = drive.google_request(
                "PATCH",
                f"{UPLOAD_API}/{found['id']}",
                params={"uploadType": "media", "supportsAllDrives": "true"},
                content=data,
                headers={**h, "Content-Type": "application/zip"},
                timeout=120,
            )
        else:
            meta = json.dumps({"name": _file_name(), "parents": [root]})
            r = drive.google_request(
                "POST",
                UPLOAD_API,
                params={"uploadType": "multipart", "fields": "id", "supportsAllDrives": "true"},
                files={
                    "metadata": ("metadata", meta, "application/json; charset=UTF-8"),
                    "file": (_file_name(), data, "application/zip"),
                },
                headers=h,
                timeout=120,
            )
        r.raise_for_status()
    except httpx.HTTPError as e:
        return {
            "ok": False,
            "status": "skipped",
            "reason": f"드라이브 올리기 실패({type(e).__name__})",
        }
    p = get_settings().data_path / STATE_FILE
    p.write_text(
        json.dumps({"fp": fp, "at": datetime.now(UTC).isoformat(), "size": len(data)}),
        encoding="utf-8",
    )
    log.info("work snapshot pushed (%d bytes)", len(data))
    return {"ok": True, "status": "pushed", "reason": ""}


def restore(data: bytes, db_path: Path, data_dir: Path) -> dict:
    """zip → DB 파일·설정 파일. 이미 있는 설정 파일은 덮지 않는다(배포 서버에서 바꾼 값 보호)."""
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = set(z.namelist())
        if DB_ENTRY not in names:
            raise ValueError("작업 데이터에 DB가 없음")
        db_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = db_path.with_suffix(".restore")
        tmp.write_bytes(z.read(DB_ENTRY))
        tmp.replace(db_path)
        data_dir.mkdir(parents=True, exist_ok=True)
        for n in DATA_FILES:
            entry = f"data/{n}"
            if entry in names and not (data_dir / n).exists():
                (data_dir / n).write_bytes(z.read(entry))
        return json.loads(z.read(MANIFEST)) if MANIFEST in names else {}


def pull_if_empty() -> dict:
    """배포 서버: DB 파일이 아직 없으면 드라이브의 작업 데이터를 받아 채운다. 프로세스마다 한 번만 시도."""
    if not config.ON_VERCEL:
        return {"ok": False, "status": "skipped", "reason": "배포 서버 아님"}
    path = _db_path()
    key = str(path)
    if key in _PULLED:
        return {"ok": False, "status": "skipped", "reason": "이미 시도함"}
    with _PULL_LOCK:
        if key in _PULLED:
            return {"ok": False, "status": "skipped", "reason": "이미 시도함"}
        _PULLED.add(key)
        if path.exists():
            return {"ok": False, "status": "skipped", "reason": "DB 있음"}
        try:
            return _pull(path)
        except Exception as e:  # noqa: BLE001 - 받기 실패여도 빈 DB로 계속 동작
            log.warning("work snapshot pull failed: %s", type(e).__name__)
            return {"ok": False, "status": "failed", "reason": type(e).__name__}


def _pull(path: Path) -> dict:
    from app.core.storage import drive

    s = get_settings()
    root = (
        s.drive_write_folder_id or s.drive_inbox_folder_id
    )  # 읽기만 하므로 접수 폴더 값이어도 된다(같은 연습용 드라이브)
    h = google_auth.headers()
    if not root or not h:
        return {"ok": False, "status": "skipped", "reason": "드라이브 연결 없음"}
    found = _find(root, h)
    if not found:
        return {"ok": False, "status": "skipped", "reason": "드라이브에 작업 데이터 없음"}
    man = restore(drive.download(found["id"], h), path, get_settings().data_path)
    log.info("work snapshot restored (%d tables)", len(man.get("tables", {})))
    return {"ok": True, "status": "restored", "reason": "", "at": man.get("at", "")}


# ── 이 PC: 주기적으로 올리기 ─────────────────────────────────────────

PUSH_EVERY_SEC = 120  # 지문은 로컬에서 계산 → 바뀐 게 없으면 드라이브를 부르지 않는다
_STOP = threading.Event()


def start_background() -> threading.Thread | None:
    """이 PC 서버가 켜져 있는 동안 2분마다 바뀐 게 있으면 올린다. 배포 서버·테스트에서는 켜지 않는다."""
    import sys

    if config.ON_VERCEL or "pytest" in sys.modules:
        return None
    _STOP.clear()

    def loop() -> None:
        while not _STOP.wait(PUSH_EVERY_SEC):
            try:
                push()
            except Exception as e:  # noqa: BLE001 - 올리기 실패는 다음 주기에 다시
                log.warning("work snapshot push failed: %s", type(e).__name__)

    t = threading.Thread(target=loop, name="work-snapshot", daemon=True)
    t.start()
    return t


def stop_background() -> None:
    _STOP.set()
