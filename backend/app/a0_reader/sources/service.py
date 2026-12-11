"""검역 리스트 ① 서류 가져오기 — 내 PC 말고 두 곳에서 (HS 요청 11/28). 담당: KHS [신규]

- DB(Supabase): 고객사 자료 표 samc_files(선적서류·서류 접수)를 폴더 단위(폴더 1개 = 선적서류 1건, RULES 11-1)로
  보여 주고, 고른 폴더의 원본을 비공개 Storage(samc-originals)에서 받아 서류 올리기와 같은 처리를 한다.
  Supabase는 읽기만 한다(쓰기 없음, AGENTS 0-4). 로그인 토큰은 화면 로그인 세션 것 → 없으면 .env 프로그램 계정.
- 구글 드라이브: .env의 접수 폴더·공유 자료 폴더 아래에서 서류가 든 폴더를 찾아 같은 처리를 한다(읽기만).
- 같은 파일(sha256)을 두 번 가져오면 새 선적 건을 만들지 않는다. 새 파일만 그 건에 더한다. final_value는
  process_upload가 그대로 지킨다(재실행이 덮지 않음, AGENTS 0-5).
- 파일 이름·경로는 이 PC 화면에만 보인다. 로그(audit)에는 개수만 남긴다.
"""

import hashlib
from collections import defaultdict
from pathlib import PurePosixPath

import httpx

from app.a0_reader.sources import tags
from app.a1_history.rows import service as rows_service
from app.core import llm
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive, google_auth, local_db, public_db

SHIPPING_CATEGORIES = ("shipping_docs", "intake")
CATEGORY_LABEL = {"shipping_docs": "선적서류", "intake": "서류 접수"}
# 검역 리스트가 아닌 서류(성적서·수입신고서는 탭 2, 검역 이력·품목사항 시트는 결과물)
SKIP_KINDS = {"test_report", "import_decl", "history_sheet", "item_sheet"}
# 서류 접수/{화주}/현품사진 및 한글표시 사항/{모델}/ 은 모델 자료(재질 근거 ④, 탭 4)라 선적 건이 아니다(공유 드라이브 지도 11/28)
SKIP_PATH_WORDS = (
    "현품사진",
    "정밀실적",
    "처리완료",
    "처리 완료",
    "확인 필요",
    "결과물",
)  # 결과물 = 프로그램이 만든 시트
DOC_EXTS = {".pdf", ".xlsx", ".xlsm", ".xls", ".csv", ".jpg", ".jpeg", ".png"}
MAX_IMPORT = 20  # 한 번에 가져올 선적 건 수 상한(화면이 오래 멈추지 않게)

NO_DB = (
    "DB(Supabase)에 로그인하지 못했습니다. .env의 SUPABASE_URL·SUPABASE_ANON_KEY가 팀 프로젝트 값인지, "
    "ADMIN_USERNAME·ADMIN_PASSWORD가 프로그램 계정인지 확인해 주세요."
)


# ── 가져오기 기록(imports 표) ───────────────────────────────────────────
def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _imported_refs(shipper_id: str, source: str) -> dict[str, str]:
    """{ref: folder_id} — 지금도 남아 있는 선적 건만(삭제한 건은 다시 가져올 수 있게)."""
    with local_db.transaction() as conn:
        rows = conn.execute(
            "select i.ref, i.folder_id from imports i"
            " where i.shipper_id = ? and i.source = ?"
            " and exists(select 1 from documents d where d.folder_id = i.folder_id)",
            (shipper_id, source),
        ).fetchall()
    return {r["ref"]: r["folder_id"] for r in rows}


def sha256(data: bytes) -> str:
    return _sha(data)


def already_imported(shipper_id: str, datas: list[bytes]) -> dict[str, str]:
    """{sha256: folder_id} — 이미 들어와 있는 같은 파일(내 PC 올리기도 이것으로 막는다, HS 결정 11/30)."""
    return _folders_for_sha(shipper_id, [_sha(d) for d in datas])


def _folders_for_sha(shipper_id: str, shas: list[str]) -> dict[str, str]:
    """{sha256: folder_id} — 이미 들어와 있고 그 선적 건이 아직 있는 파일."""
    if not shas:
        return {}
    marks = ",".join("?" * len(shas))
    with local_db.transaction() as conn:
        rows = conn.execute(
            f"select i.sha256, i.folder_id from imports i where i.shipper_id = ?"
            f" and i.sha256 in ({marks})"
            " and exists(select 1 from documents d where d.folder_id = i.folder_id)",
            (shipper_id, *shas),
        ).fetchall()
    out = {r["sha256"]: r["folder_id"] for r in rows}
    # 가져오기 기록이 없는 예전 서류(imports 표 전에 올린 것)도 저장된 원본 해시로 찾는다(11/30: 11/27 올린 건과 겹침 확인)
    want = set(shas) - set(out)
    if want:
        with local_db.transaction() as conn:
            folder = {
                r["doc_id"]: r["folder_id"]
                for r in conn.execute(
                    "select doc_id, folder_id from documents where shipper_id = ?", (shipper_id,)
                ).fetchall()
            }
        for doc_id, sha in tags.doc_shas(shipper_id=shipper_id).items():
            if sha in want and doc_id in folder:
                out.setdefault(sha, folder[doc_id])
    return out


def record(shipper_id: str, source: str, items: list[tuple[str, bytes]], folder_id: str) -> None:
    """가져온 파일 기록. items = [(ref, 바이트)]. 내 PC 올리기도 기록해 두면 DB·드라이브에서 같은 파일을 또 들이지 않는다."""
    _record_rows(shipper_id, source, [(ref, _sha(data), folder_id) for ref, data in items])


def _record_rows(shipper_id: str, source: str, rows: list[tuple[str, str, str]]) -> None:
    """rows = [(ref, sha256, folder_id)]"""
    if not rows:
        return
    with local_db.transaction() as conn:
        conn.executemany(
            "insert or replace into imports(shipper_id, source, ref, sha256, folder_id)"
            " values (?, ?, ?, ?, ?)",
            [(shipper_id, source, ref, sha, fid) for ref, sha, fid in rows],
        )


def _switch_count(shipper_id: str, source: str, shas: set[str]) -> int:
    """이미 들어온 같은 파일을 이번 출처로 기록하면 출처가 'DB'에서 바뀌는 서류 수(DB → 구글 드라이브, HS 11/30)."""
    if not shas:
        return 0
    by_sha = tags._sources_by_sha(shipper_id)
    n = 0
    for sha in tags.doc_shas(shipper_id=shipper_id).values():
        if sha in shas:
            before = tags.best(by_sha.get(sha, set()))
            after = tags.best(by_sha.get(sha, set()) | {source})
            n += before == "db" and after != "db"
    return n


def import_files(
    shipper_id: str, source: str, label: str, files: list[tuple[str, str, bytes]]
) -> dict:
    """files = [(ref, 파일 이름, 바이트)] 한 선적 건. 같은 파일은 건너뛰고 새 파일만 처리한다.
    건너뛴 같은 파일도 이번 출처로 기록한다 → DB로 먼저 들어온 서류가 '구글 드라이브' 출처로 바뀐다(값은 그대로)."""
    shas = {ref: _sha(d) for ref, _, d in files}
    by_sha = _folders_for_sha(shipper_id, list(shas.values()))
    new = [f for f in files if shas[f[0]] not in by_sha]
    old = [(ref, shas[ref], by_sha[shas[ref]]) for ref, _, _ in files if shas[ref] in by_sha]
    switched = _switch_count(shipper_id, source, {sha for _, sha, _ in old})
    _record_rows(shipper_id, source, old)
    folder_id = next(iter(by_sha.values()), None)
    base = {"label": label, "files": len(files), "switched": switched}
    if not new:
        return {**base, "status": "skipped", "folder_id": folder_id, "bl_no": "", "rows": 0,
                "new_files": 0, "warnings": []}  # fmt: skip
    out = rows_service.process_upload(
        shipper_id,
        [(name, data) for _, name, data in new],
        folder_id,
        save_to_drive=source != "drive",
    )
    record(shipper_id, source, [(ref, data) for ref, _, data in new], out["folder_id"])
    warnings = [w for d in out.get("documents", []) for w in d.get("warnings", [])]
    warnings += list(out.get("warnings", []))
    return {
        **base,
        "status": "added" if folder_id else "imported",
        "folder_id": out["folder_id"],
        "bl_no": out.get("bl_no", ""),
        "rows": len(out.get("created", [])) + len(out.get("updated", [])),
        "new_files": len(new),
        "warnings": sorted(set(warnings))[:8],
    }


def _summary(results: list[dict], source: str, shipper_id: str) -> dict:
    local_db.audit(
        f"import_{source}",
        shipper_id,
        f"shipments={len(results)} "
        f"new={sum(r['status'] != 'skipped' for r in results)} "
        f"failed={sum(r['status'] == 'failed' for r in results)}",
    )
    problem = llm.last_problem()
    switched = sum(r.get("switched", 0) for r in results)
    return {"ok": True, "reason": "", "results": results, "ai_note": problem, "switched": switched}


# ── DB(Supabase) ────────────────────────────────────────────────────────
def samc_shipper(shipper_id: str) -> str:
    """화주 id(A·B) → DB 화주 표기(A기업·B기업, 가명)."""
    return f"{shipper_id.upper()}기업"


def _db_token(session_token: str | None) -> str:
    if session_token:
        return session_token
    from app.core.mask_names import _login

    try:
        tok = _login()
    except httpx.HTTPError:
        tok = None
    if not tok:
        raise AppError("db_login", NO_DB, 503)
    return tok


def _select_all(table: str, params: dict[str, str], token: str) -> list[dict]:
    out: list[dict] = []
    offset = 0
    while True:
        rows = public_db.select(
            table, {**params, "offset": str(offset)}, user_token=token, limit=1000
        )
        out += rows
        if len(rows) < 1000:
            return out
        offset += 1000


def _db_files(shipper_id: str | None, token: str) -> list[dict]:
    params = {
        "select": "path,category,doc_kind,shipper,ext,size,sha256,storage_path",
        "category": f"in.({','.join(SHIPPING_CATEGORIES)})",
        "order": "path",
    }
    if shipper_id:
        params["shipper"] = f"eq.{samc_shipper(shipper_id)}"
    files = _select_all("samc_files", params, token)
    return [
        f
        for f in files
        if f.get("storage_path")
        and f.get("doc_kind") not in SKIP_KINDS
        and not any(w in f["path"] for w in SKIP_PATH_WORDS)
        and str(f.get("ext") or PurePosixPath(f["path"]).suffix).lower() in DOC_EXTS
    ]


def _group(files: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = defaultdict(list)
    for f in files:
        groups[str(PurePosixPath(f["path"]).parent)].append(f)
    return groups


def _db_label(key: str) -> str:
    parts = key.split("/")
    return " / ".join(parts[1:]) if len(parts) > 1 else key


DB_OFF = (
    "DB에서 선적서류 가져오기는 꺼져 있습니다. 같은 선적서류가 구글 드라이브에 있어 두 번 들어오지 않게 "
    "[구글 드라이브에서 고르기]를 써 주세요(.env READER_DB_IMPORT_ENABLED, HS 결정 11/30)."
)


def db_import_enabled() -> bool:
    return bool(get_settings().reader_db_import_enabled)


def _require_db_import() -> None:
    """DB 선적서류 가져오기(① [DB에서 고르기])만 막는다. 다른 Supabase 읽기는 이 함수를 거치지 않는다."""
    if not db_import_enabled():
        raise AppError("db_import_off", DB_OFF, 409)


def db_shipments(shipper_id: str, session_token: str | None, all_shippers: bool = False) -> dict:
    """DB의 선적 건 목록(폴더 = 1건). 화주가 다른 폴더는 all_shippers일 때만."""
    _require_db_import()
    s = get_settings()
    if not s.supabase_url or not s.supabase_anon_key:
        return {
            "ok": False,
            "reason": ".env에 SUPABASE_URL·SUPABASE_ANON_KEY가 없습니다.",
            "shipments": [],
        }
    try:
        token = _db_token(session_token)
        files = _db_files(None if all_shippers else shipper_id, token)
    except AppError as e:
        reason = NO_DB if e.code in ("db_login", "supabase_error") else e.message
        return {"ok": False, "reason": reason, "shipments": []}
    except httpx.HTTPError:
        return {
            "ok": False,
            "reason": "DB(Supabase)에 연결하지 못했습니다(네트워크).",
            "shipments": [],
        }
    done = _imported_refs(shipper_id, "db")
    out = []
    for key, fs in sorted(_group(files).items()):
        hit = sum(f["path"] in done for f in fs)
        out.append(
            {
                "key": key,
                "label": _db_label(key),
                "category": CATEGORY_LABEL.get(fs[0].get("category", ""), ""),
                "shipper": fs[0].get("shipper") or "",
                "files": [
                    {
                        "ref": f["path"],
                        "name": PurePosixPath(f["path"]).name,
                        "kind": f.get("doc_kind") or "",
                        "size": f.get("size") or 0,
                    }
                    for f in fs
                ],  # fmt: skip
                "imported": hit == len(fs),
                "imported_files": hit,
            }
        )
    return {
        "ok": True,
        "reason": "" if out else "DB에 이 화주의 선적서류 폴더가 없습니다.",
        "shipments": out,
    }


def db_import(shipper_id: str, keys: list[str], session_token: str | None) -> dict:
    _require_db_import()
    if not keys:
        raise AppError("invalid_input", "가져올 선적 건을 골라 주세요.")
    if len(keys) > MAX_IMPORT:
        raise AppError("invalid_input", f"한 번에 {MAX_IMPORT}건까지 가져올 수 있습니다.")
    token = _db_token(session_token)
    groups = _group(_db_files(None, token))
    results = []
    for key in keys:
        label = _db_label(key)
        fs = groups.get(key)
        if not fs:
            results.append(_failed(label, "DB에서 이 폴더를 찾지 못했습니다."))
            continue
        try:
            got = [
                (f["path"], PurePosixPath(f["path"]).name,
                 public_db.download_original(f["storage_path"], token))
                for f in fs
            ]  # fmt: skip
            results.append(import_files(shipper_id, "db", label, got))
        except (AppError, httpx.HTTPError) as e:
            results.append(_failed(label, getattr(e, "message", "") or "원본 받기 실패"))
    return _summary(results, "db", shipper_id)


def _failed(label: str, why: str) -> dict:
    return {"label": label, "files": 0, "status": "failed", "folder_id": None, "bl_no": "",
            "rows": 0, "new_files": 0, "switched": 0, "warnings": [why]}  # fmt: skip


# ── 구글 드라이브 ──────────────────────────────────────────────────────
def _drive_label(item: dict) -> str:
    root = {k: name for k, name, _ in drive.roots()}.get(item["root"], "")
    return f"{root} › " + " / ".join(item["path"])


def _matches(path: list[str], shipper_id: str, display: str) -> bool:
    # 결과물·접수 드라이브는 가명 폴더 'A사'를 쓴다 → 화면 이름 'A사(가전)'의 괄호 앞도 같은 화주로 본다(HS 12/10)
    short = display.split("(")[0].strip()
    keys = {shipper_id.upper(), samc_shipper(shipper_id), display, short} - {""}
    return any(seg.strip() in keys or seg.startswith(samc_shipper(shipper_id)) for seg in path)


def shipper_shipping_root(shipper_id: str) -> tuple[str, str, str] | None:
    """기업 설정에 연결된 화주 폴더(JUJ, 경로 잡기) 안 '선적서류' 폴더 → (키, 화면 이름, id). 없으면 None(12/11 LSY).
    폴더 id는 서버 안에서만 쓴다(응답·로그에 넣지 않음)."""
    from app.a4_settings.drive_folders.service import folder_id_for

    base = folder_id_for(shipper_id)
    sub = drive.shipper_shipping_folder(base) if base else ""
    if not sub:
        return None
    return ("shipper", f"{samc_shipper(shipper_id)} › {drive.SHIPPER_SHIPPING_DIR}", sub)


def drive_shipments(shipper_id: str, display: str = "", all_shippers: bool = False) -> dict:
    # 1순위(12/11 팀 구조): 연결된 화주 폴더 › 선적서류 › B/L 폴더(이름은 무엇이든 폴더 1개 = 선적 1건).
    # 처리완료·결과물은 화주 폴더 바로 아래 다른 폴더라 여기서는 보지 않는다. 없으면 예전처럼 공유 폴더를 훑는다
    own = None if all_shippers else shipper_shipping_root(shipper_id)
    items, why = drive.shipment_folders([own]) if own else drive.shipment_folders()
    if own:
        for it in items:
            it["label"] = f"{own[1]} › " + " / ".join(it["path"])
    if why and not items:
        return {"ok": False, "reason": why, "shipments": []}
    done = _imported_refs(shipper_id, "drive")
    out = []
    for it in items:
        # 현품사진·라벨 폴더는 모델 자료(탭 4)라 이 탭에 보이지 않는다(HS 요청 11/30)
        if any(w in seg for seg in it["path"] for w in SKIP_PATH_WORDS):
            continue
        mine = bool(own) or _matches(it["path"], shipper_id, display)
        if not all_shippers and not mine:
            continue
        hit = sum(f["id"] in done for f in it["files"])
        out.append(
            {
                "key": it["folder_id"],
                "label": it.get("label") or _drive_label(it),
                "category": "",
                "shipper": samc_shipper(shipper_id) if mine else "",
                "files": [
                    {
                        "ref": f["id"],
                        "name": f.get("name", ""),
                        "kind": "",
                        "size": int(f.get("size") or 0),
                    }
                    for f in it["files"]
                ],  # fmt: skip
                "imported": hit == len(it["files"]),
                "imported_files": hit,
            }
        )
    reason = why or ("" if out else "드라이브에서 이 화주 이름(A·A기업 등)이 들어간 서류 폴더를 찾지 못했습니다. "
                             "'모든 폴더 보기'를 켜 보세요.")  # fmt: skip
    return {"ok": True, "reason": reason, "shipments": out}


def drive_import(shipper_id: str, keys: list[str], labels: dict[str, str] | None = None) -> dict:
    if not keys:
        raise AppError("invalid_input", "가져올 폴더를 골라 주세요.")
    if len(keys) > MAX_IMPORT:
        raise AppError("invalid_input", f"한 번에 {MAX_IMPORT}건까지 가져올 수 있습니다.")
    if not drive.status()["ok"]:
        raise AppError("drive_off", f"드라이브 미연결: {drive.status()['reason']}", 503)
    results = []
    moves = _own_moves(shipper_id, keys)
    for key in keys:
        label = (labels or {}).get(key) or key
        try:
            got = []
            for f in drive.files_in(key):
                d = drive.download_doc(f)
                if d:
                    got.append((f["id"], d[0], d[1]))
            if not got:
                results.append(_failed(label, "폴더에 서류 파일이 없습니다."))
                continue
            res = import_files(shipper_id, "drive", label, got)
            results.append(res)
            # 다 읽어 검역 리스트에 들어갔으면 그 폴더를 화주 폴더/처리완료로 옮긴다(12/11 팀 구조).
            # 화주 '선적서류' 폴더에서 가져온 건만(공유 폴더 등 다른 곳의 자료는 옮기지 않음)
            if (
                moves is not None
                and res["status"] != "failed"
                and (res["rows"] or res["status"] == "skipped")
            ):
                moves.append((key, res))
        except httpx.HTTPError as e:
            results.append(_failed(label, f"드라이브 받기 실패({type(e).__name__})"))
    _move_done(shipper_id, moves or [])
    return _summary(results, "drive", shipper_id)


def _own_moves(shipper_id: str, keys: list[str]) -> list | None:
    """고른 폴더가 모두 이 화주 '선적서류' 폴더 안이면 옮길 목록(빈 list), 아니면 None(옮기지 않음)."""
    own = shipper_shipping_root(shipper_id)
    if not own:
        return None
    items, _ = drive.shipment_folders([own])
    inside = {it["folder_id"] for it in items}
    return [] if set(keys) <= inside else None


def _move_done(shipper_id: str, moves: list) -> None:
    """가져온 선적 건 폴더 → 처리완료. 결과는 각 건의 archived(moved·already·conflict·error)에 적는다."""
    if not moves:
        return
    from app.a1_history.archive.service import move_folder_done

    h = google_auth.headers()
    for key, res in moves:
        out = (
            move_folder_done(shipper_id, key, h)
            if h
            else {"status": "error", "reason": "google_login_required"}
        )
        res["archived"] = out["status"]
        if out["status"] not in ("moved", "already"):
            res.setdefault("warnings", []).append(
                f"처리완료로 옮기지 못함({out['status']} {out['reason']})".strip()
            )


def sources_status(session_token: str | None) -> dict:
    """화면 위 작은 상태: DB·드라이브를 쓸 수 있는지(값·키는 내보내지 않음)."""
    s = get_settings()
    db_ok = bool(s.supabase_url and s.supabase_anon_key) and bool(
        session_token or (s.admin_username and s.admin_password)
    )
    st = drive.status()
    on = db_import_enabled()
    return {
        "db": {
            "ok": db_ok and on,
            "enabled": on,
            "reason": DB_OFF if not on else ("" if db_ok else ".env Supabase 설정 없음"),
        },
        "drive": {
            "ok": st["ok"],
            "reason": st["reason"],
            "roots": [name for _, name, _ in drive.roots()],
        },  # fmt: skip
    }
