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

from app.a1_history.rows import service as rows_service
from app.core import llm
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive, local_db, public_db

SHIPPING_CATEGORIES = ("shipping_docs", "intake")
CATEGORY_LABEL = {"shipping_docs": "선적서류", "intake": "서류 접수"}
# 검역 리스트가 아닌 서류(성적서·수입신고서는 탭 2, 검역 이력·품목사항 시트는 결과물)
SKIP_KINDS = {"test_report", "import_decl", "history_sheet", "item_sheet"}
# 서류 접수/{화주}/현품사진 및 한글표시 사항/{모델}/ 은 모델 자료(재질 근거 ④, 탭 4)라 선적 건이 아니다(공유 드라이브 지도 11/28)
SKIP_PATH_WORDS = ("현품사진", "정밀실적", "처리완료", "확인 필요")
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
    return {r["sha256"]: r["folder_id"] for r in rows}


def record(shipper_id: str, source: str, items: list[tuple[str, bytes]], folder_id: str) -> None:
    """가져온 파일 기록. items = [(ref, 바이트)]. 내 PC 올리기도 기록해 두면 DB·드라이브에서 같은 파일을 또 들이지 않는다."""
    with local_db.transaction() as conn:
        conn.executemany(
            "insert or replace into imports(shipper_id, source, ref, sha256, folder_id)"
            " values (?, ?, ?, ?, ?)",
            [(shipper_id, source, ref, _sha(data), folder_id) for ref, data in items],
        )


def import_files(
    shipper_id: str, source: str, label: str, files: list[tuple[str, str, bytes]]
) -> dict:
    """files = [(ref, 파일 이름, 바이트)] 한 선적 건. 같은 파일은 건너뛰고 새 파일만 처리한다."""
    by_sha = _folders_for_sha(shipper_id, [_sha(d) for _, _, d in files])
    new = [f for f in files if _sha(f[2]) not in by_sha]
    folder_id = next(iter(by_sha.values()), None)
    base = {"label": label, "files": len(files)}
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
    return {"ok": True, "reason": "", "results": results, "ai_note": problem}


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


def db_shipments(shipper_id: str, session_token: str | None, all_shippers: bool = False) -> dict:
    """DB의 선적 건 목록(폴더 = 1건). 화주가 다른 폴더는 all_shippers일 때만."""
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
            "rows": 0, "new_files": 0, "warnings": [why]}  # fmt: skip


# ── 구글 드라이브 ──────────────────────────────────────────────────────
def _drive_label(item: dict) -> str:
    root = {k: name for k, name, _ in drive.roots()}.get(item["root"], "")
    return f"{root} › " + " / ".join(item["path"])


def _matches(path: list[str], shipper_id: str, display: str) -> bool:
    keys = {shipper_id.upper(), samc_shipper(shipper_id), display}
    return any(seg.strip() in keys or seg.startswith(samc_shipper(shipper_id)) for seg in path)


def drive_shipments(shipper_id: str, display: str = "", all_shippers: bool = False) -> dict:
    items, why = drive.shipment_folders()
    if why and not items:
        return {"ok": False, "reason": why, "shipments": []}
    done = _imported_refs(shipper_id, "drive")
    out = []
    for it in items:
        mine = _matches(it["path"], shipper_id, display)
        if not all_shippers and not mine:
            continue
        hit = sum(f["id"] in done for f in it["files"])
        out.append(
            {
                "key": it["folder_id"],
                "label": _drive_label(it),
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
            results.append(import_files(shipper_id, "drive", label, got))
        except httpx.HTTPError as e:
            results.append(_failed(label, f"드라이브 받기 실패({type(e).__name__})"))
    return _summary(results, "drive", shipper_id)


def sources_status(session_token: str | None) -> dict:
    """화면 위 작은 상태: DB·드라이브를 쓸 수 있는지(값·키는 내보내지 않음)."""
    s = get_settings()
    db_ok = bool(s.supabase_url and s.supabase_anon_key) and bool(
        session_token or (s.admin_username and s.admin_password)
    )
    st = drive.status()
    return {
        "db": {"ok": db_ok, "reason": "" if db_ok else ".env Supabase 설정 없음"},
        "drive": {
            "ok": st["ok"],
            "reason": st["reason"],
            "roots": [name for _, name, _ in drive.roots()],
        },  # fmt: skip
    }
