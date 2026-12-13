"""화주설정 › 접수 › [드라이브에서 서류 가져오기] 창의 [서류 다운로드 받기](12/11 HS). 담당: JUJ

체크한 파일만 PC로 받는다. 읽기만 한다 — 행 생성·'가져옴' 기록·드라이브 이동·삭제는 하지 않는다.
- 대상: KHS 공개 함수 a0_reader.sources.service.drive_shipments(지금 화주, 모든 폴더 보기 끔)가 돌려준
  '연결된 화주 폴더 › 선적서류' 안 접수 폴더와 그 서류만. 화주 이름으로 따로 찾지 않는다.
  선적서류 폴더가 없으면(shipper_shipping_root 없음) 받지 않는다 — 그때 KHS 함수는 공유 폴더를 훑으므로
  다른 화주 자료가 섞이지 않게 막는다. 처리완료·결과물·현품사진 폴더는 KHS 목록에 없으므로 받을 수 없다.
- 고른 파일이 이 목록에 없으면(다른 화주·처리완료·목록 바뀜) 받지 않고 이유를 돌려준다.
- 받기는 core drive.files_in·download_doc(구글 시트는 엑셀로). 1개면 그 파일, 여러 개면 ZIP.
  ZIP 안은 '선적서류' 아래 폴더 경로를 그대로 두고, 같은 경로·이름이 겹치면 ' (2)'를 붙여 덮어쓰지 않는다.
- 만든 파일은 DATA_DIR/intake_downloads/에 잠시 두고(HOLD_MIN분) 화면이 한 번 받아 가면 지운다.
- 응답·로그에 폴더·파일 ID를 넣지 않는다. 화면으로 보내는 파일 이름은 화면 마스킹(core/masking)을 거친다.
"""

import io
import json
import re
import secrets
import time
import zipfile
from datetime import date
from pathlib import Path

import httpx

from app.a0_reader.sources import service as sources
from app.core import masking
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive, local_db

MAX_FILES = 100  # 한 번에 받을 파일 수 상한(드라이브 조회 수·응답 크기)
MAX_BYTES = 300 * 1024 * 1024  # 한 번에 받을 전체 크기 상한
HOLD_MIN = 30  # 만든 파일을 받아 가기를 기다리는 시간(분)
SEP = " › "
_BAD = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def _hold_dir() -> Path:
    d = get_settings().path(get_settings().data_dir) / "intake_downloads"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _clean_old(now: float | None = None) -> None:
    now = now or time.time()
    for p in _hold_dir().glob("*"):
        try:
            if now - p.stat().st_mtime > HOLD_MIN * 60:
                p.unlink()
        except OSError:
            pass


def safe_part(name: str) -> str:
    """ZIP·파일 이름 한 칸: 경로 구분자·윈도우에서 못 쓰는 글자는 '_', '.'·'..'·빈 이름은 '_'."""
    s = _BAD.sub("_", str(name or "")).strip().rstrip(".")
    return s if s and s not in (".", "..") else "_"


def zip_paths(entries: list[tuple[list[str], str]]) -> list[str]:
    """순수 함수: [(폴더 경로, 파일 이름)] → ZIP 안 경로. 같은 경로가 겹치면 ' (2)'·' (3)'을 붙인다(대소문자 무시)."""
    used: set[str] = set()
    out = []
    for folders, name in entries:
        base = "/".join(safe_part(p) for p in folders)
        stem, dot, ext = safe_part(name).rpartition(".")
        if not dot:
            stem, ext = ext, ""
        n = 1
        while True:
            fname = f"{stem}{f' ({n})' if n > 1 else ''}{'.' + ext if dot else ''}"
            path = f"{base}/{fname}" if base else fname
            if path.casefold() not in used:
                used.add(path.casefold())
                out.append(path)
                break
            n += 1
    return out


def _reason(e: Exception) -> str:
    code = getattr(getattr(e, "response", None), "status_code", None)
    if code in (401, 403):
        return "권한 없음(폴더 공유·로그인 계정 확인)"
    if code == 404:
        return "드라이브에서 파일을 찾지 못함(옮겨졌거나 지워짐)"
    return f"드라이브 통신 오류({type(e).__name__})"


def prepare(shipper_id: str, picks: list[dict[str, str]]) -> dict:
    """picks: [{key: 접수 폴더 key, ref: 파일 ref}] (KHS 목록 응답 그대로) → 받을 파일을 만들어 두고
    {file_id, filename, files_ok, failed:[{name, reason}], requested, size}. 받은 파일이 없으면 file_id = ''."""
    if not picks:
        raise AppError("invalid_input", "받을 파일을 골라 주세요.")
    if len(picks) > MAX_FILES:
        raise AppError("invalid_input", f"한 번에 {MAX_FILES}개까지 받을 수 있습니다.")
    own = sources.shipper_shipping_root(shipper_id)
    if not own:
        raise AppError(
            "not_ready",
            "연결된 화주 폴더에서 '선적서류' 폴더를 찾지 못해 받을 수 없습니다.",
            409,
        )
    listing = sources.drive_shipments(shipper_id, "", False)
    if not listing.get("ok"):
        raise AppError("drive_off", listing.get("reason") or "드라이브를 읽지 못했습니다.", 503)
    prefix = own[1] + SEP
    allowed = {
        s["key"]: s for s in listing["shipments"] if str(s.get("label", "")).startswith(prefix)
    }
    names = masking.screen_names()
    show = (lambda n: masking.mask_screen_text(n, names)) if names else (lambda n: "(이름 숨김)")

    failed: list[dict[str, str]] = []
    wanted: dict[str, list[str]] = {}
    seen: set[tuple[str, str]] = set()
    for p in picks:
        key, ref = str(p.get("key", "")), str(p.get("ref", ""))
        if (key, ref) in seen:
            continue
        seen.add((key, ref))
        ship = allowed.get(key)
        file = next((f for f in (ship or {}).get("files", []) if f["ref"] == ref), None)
        if not file:
            failed.append(
                {
                    "name": "(목록에 없는 파일)",
                    "reason": "이 화주 선적서류 목록에 없어 받지 않음(목록을 새로 보세요)",
                }
            )
            continue
        wanted.setdefault(key, []).append(ref)

    got: list[tuple[list[str], str, bytes]] = []
    total = 0
    for key, refs in wanted.items():
        ship = allowed[key]
        folders = str(ship["label"])[len(prefix) :].split(" / ")
        listed = {f["ref"]: f["name"] for f in ship["files"]}
        try:
            live = {str(f.get("id")): f for f in drive.files_in(key)}
        except httpx.HTTPError as e:
            failed += [{"name": show(listed[r]), "reason": _reason(e)} for r in refs]
            continue
        for ref in refs:
            f = live.get(ref)
            if not f:
                failed.append(
                    {
                        "name": show(listed[ref]),
                        "reason": "드라이브 폴더에 이 파일이 없음(옮겨졌거나 지워짐)",
                    }
                )
                continue
            try:
                d = drive.download_doc(f)
            except httpx.HTTPError as e:
                failed.append({"name": show(listed[ref]), "reason": _reason(e)})
                continue
            if not d:
                failed.append(
                    {"name": show(listed[ref]), "reason": "구글 로그인이 필요합니다(연결 설정)"}
                )
                continue
            if total + len(d[1]) > MAX_BYTES:
                failed.append(
                    {
                        "name": show(listed[ref]),
                        "reason": f"한 번에 {MAX_BYTES // 1024 // 1024}MB까지만 받음",
                    }
                )
                continue
            total += len(d[1])
            got.append((folders, d[0] or listed[ref], d[1]))

    out = {"file_id": "", "filename": "", "files_ok": len(got), "failed": failed,
           "requested": len(seen), "size": 0}  # fmt: skip
    if not got:
        return out
    _clean_old()
    if len(got) == 1:
        filename, data = safe_part(got[0][1]), got[0][2]
    else:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
            for path, (_, _, body) in zip(zip_paths([(f, n) for f, n, _ in got]), got, strict=True):
                z.writestr(path, body)
        filename, data = (
            f"선적서류_{safe_part(shipper_id)}_{date.today():%Y%m%d}.zip",
            buf.getvalue(),
        )
    file_id = secrets.token_urlsafe(16)
    (_hold_dir() / f"{file_id}.bin").write_bytes(data)
    (_hold_dir() / f"{file_id}.json").write_text(
        json.dumps({"shipper_id": shipper_id, "filename": filename}, ensure_ascii=False),
        encoding="utf-8",
    )
    local_db.audit("intake_download", shipper_id, f"files={len(got)} failed={len(failed)}")
    return {**out, "file_id": file_id, "filename": filename, "size": len(data)}


def take(shipper_id: str, file_id: str) -> tuple[str, bytes]:
    """만든 파일을 한 번 돌려주고 지운다. 다른 화주의 것·없는 것·시간이 지난 것은 404."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{8,64}", file_id or ""):
        raise AppError("not_found", "받을 파일이 없습니다.", 404)
    _clean_old()
    meta_p, data_p = _hold_dir() / f"{file_id}.json", _hold_dir() / f"{file_id}.bin"
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8"))
        data = data_p.read_bytes()
    except (OSError, ValueError):
        raise AppError(
            "not_found", "받을 파일이 없습니다(시간이 지났으면 다시 받으세요).", 404
        ) from None
    if meta.get("shipper_id") != shipper_id:
        raise AppError("not_found", "받을 파일이 없습니다.", 404)
    for p in (meta_p, data_p):
        p.unlink(missing_ok=True)
    return str(meta.get("filename") or "download.bin"), data
