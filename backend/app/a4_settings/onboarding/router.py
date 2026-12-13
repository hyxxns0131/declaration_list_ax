"""새 화주 첫 선적서류·AI 설정 추천 API (HS 12/12). 담당: KHS

'AI로 화주 설정하기'(HS 12/12)에서만 쓴다. 일반 [화주 추가]는 이 API를 부르지 않는다.
POST /settings/shippers/{id}/first-docs   첫 선적서류(B/L 1건) → ① 기존 판독(openpyxl·xlrd·pdfplumber, a0 extract)으로 메모리에서 읽기만
                                             (검역 리스트 행은 만들지 않는다: 새 화주는 규칙이 미설정이라 행 만들기가 막힌다, 12/08 규칙)
                                          ② 읽은 B/L 번호로 드라이브 '{화주}/선적서류/{B/L}'에 저장
                                          ③ AI 설정 추천(OpenAI, 화주명 가린 뒤) → 화면용 first-setup 결과
POST /settings/shippers/{id}/first-import 규칙이 다 정해진 뒤(화면 [저장] 다음): 그 선적서류 폴더를 기존 '드라이브에서 가져오기'로
                                          읽어 검역 리스트 첫 선적 건을 만들고 '처리완료'로 옮긴다(a0 sources.drive_import 그대로)
GET  /settings/shippers/{id}/first-setup  초록(AI 추천)·질문 카드·숨긴 질문. AI 값은 설정 파일에 쓰지 않는다(화면 [저장] 때만)
"""

import hashlib
import logging
import shutil
import tempfile
from pathlib import Path

from fastapi import APIRouter, File, UploadFile
from fastapi.concurrency import run_in_threadpool

from app.a0_reader.extract.service import extract_documents
from app.a0_reader.sources import service as sources
from app.a4_settings.drive_folders import copy_upload, shipping_upload
from app.a4_settings.engine.service import SettingsIncomplete, get_rules
from app.a4_settings.onboarding import service
from app.a4_settings.shippers import registry
from app.a4_settings.shippers import service as shippers
from app.core import mask_names
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.masking import all_names
from app.core.schema.document import ParsedDocument
from app.core.storage import drive as drive_store
from app.core.storage import work_db

log = logging.getLogger(__name__)

router = APIRouter(prefix="/shippers", tags=["settings"])  # a4_settings/router.py(/settings)에 포함

MAX_FILE_MB = 30  # 서류 올리기(a0_reader)와 같은 한도
NO_BL_DIR = "B-L 확인 필요"  # B/L 번호를 못 찾았을 때 선적서류 아래 폴더 이름


def _entered_name(shipper_id: str) -> str:
    """화주 추가 창에서 입력한 화주명(등록부, DATA_DIR에만). 응답·로그에 쓰지 않고 가릴 목록에만 넣는다."""
    entry = (registry.load().get("shippers") or {}).get(shipper_id) or {}
    return " ".join(str(entry.get("shipper_name") or "").split())


def _bls(files: list[tuple[str, bytes]]) -> set[str]:
    """올린 파일들에서 읽은 B/L 번호(내용 기준, 드라이브 사본 저장과 같은 판별)."""
    got: set[str] = set()
    for name, data in files:
        try:
            bl = shipping_upload.inspect_bytes(name, data).get("bl_no") or ""
        except Exception:  # 못 읽은 파일은 B/L 판단에서 뺀다(판독 단계가 다시 본다)
            bl = ""
        if bl:
            got.add(str(bl))
    return got


def _kept(shipper_id: str) -> Path:
    """드라이브 저장이 실패했을 때 first-import가 쓸 PC 안 사본(DATA_DIR, git 제외). 가져온 뒤 지운다."""
    return get_settings().data_path / "first_setup" / f"{shipper_id}_files"


def _read_only(shipper_id: str, files: list[tuple[str, bytes]]) -> list[ParsedDocument]:
    """서류 읽기만(기존 a0 판독 그대로: 엑셀 openpyxl·xlrd, PDF pdfplumber, 모자란 칸만 OpenAI). 저장·행 만들기 없음."""
    docs: list[ParsedDocument] = []
    mask = all_names()
    with tempfile.TemporaryDirectory() as tmp:
        for i, (name, data) in enumerate(files):
            path = Path(tmp) / f"{i}_{Path(name).name}"
            path.write_bytes(data)
            try:
                docs += extract_documents(path, name, shipper_id, "first-setup", mask)
            except Exception:  # 한 파일이 깨져도 나머지로 추천한다
                log.warning("first-docs read failed: %s", Path(name).suffix, exc_info=True)
    return docs


def _copy_to_drive(shipper_id: str, bl_no: str, files: list[tuple[str, bytes]]) -> dict:
    """'{화주}/선적서류/{B/L}/파일' 사본(경로 고르기 없음). 기존 [자료 폴더 정리] 단순 사본(copy_upload)을 그대로 쓴다:
    같은 이름·같은 내용은 건너뛰고, 같은 이름·다른 내용은 덮어쓰지 않는다. 실패해도 등록·판독은 그대로."""
    folder = (bl_no or NO_BL_DIR).replace("/", "-")
    items = [
        {"name": f"{folder}/{n}", "sha256": hashlib.sha256(d).hexdigest(), "send": True}
        for n, d in files
    ]
    try:
        first = copy_upload.plan(shipper_id, copy_upload.SHIP, items)
        out = copy_upload.plan(
            shipper_id,
            copy_upload.SHIP,
            items,
            key=first["key"],
            payloads={f"{folder}/{n}": d for n, d in files},
        )
    except AppError as e:
        return {"ok": False, "reason": e.message}
    except Exception:  # 드라이브 통신 문제가 화주 등록 흐름을 막지 않게
        log.warning("first-docs drive copy failed", exc_info=True)
        return {
            "ok": False,
            "reason": "드라이브에 저장하지 못했습니다. 나중에 [자료 폴더 정리]로 올려 주세요.",
        }
    return {"ok": True, "path": f"{out.get('dest_path', '')}/{folder}"}


@router.post("/{shipper_id}/first-docs")
async def first_docs(shipper_id: str, files: list[UploadFile] = File(...)) -> dict:
    shippers.get_shipper(shipper_id)  # 없는 화주면 404
    # 이 화주는 AI 흐름 + '읽는 중'(창을 닫아도 화주 설정 화면이 기다렸다가 결과를 보인다, HS 12/12 "멈추면 어떻게 하라는 거야")
    service.start(shipper_id)
    try:
        return await _first_docs(shipper_id, files)
    except AppError as e:
        service.fail(shipper_id, e.message)
        raise
    except Exception:
        service.fail(shipper_id, "서류를 처리하지 못했습니다. 다시 올려 주세요.")
        raise


async def _first_docs(shipper_id: str, files: list[UploadFile]) -> dict:
    got: list[tuple[str, bytes]] = []
    for f in files:
        data = await f.read()
        if len(data) > MAX_FILE_MB * 1024 * 1024:
            raise AppError(
                "too_large", f"{f.filename}: {MAX_FILE_MB}MB를 넘는 파일은 올릴 수 없습니다."
            )
        got.append((f.filename or "file", data))
    if not got:
        raise AppError("invalid_input", "선적서류를 골라 주세요.")
    # 판독·OpenAI·드라이브는 오래 걸리는 동기 작업 → 작업 스레드에서(서버의 다른 요청을 막지 않게, 12/12)
    return await run_in_threadpool(_process, shipper_id, got)


def _process(shipper_id: str, got: list[tuple[str, bytes]]) -> dict:
    bls = _bls(got)
    if len(bls) > 1:
        raise AppError(
            "multi_bl",
            f"B/L이 {len(bls)}개 들어 있습니다. 첫 선적서류는 B/L 1건만 올려 주세요(나머지는 검역 리스트에서).",
            422,
        )
    # 입력한 화주명을 가릴 목록에 넣는다 → 판독·AI 추천 모두 가린 뒤에만 OpenAI로 보낸다(AGENTS 0-3·7장)
    name = _entered_name(shipper_id)
    if name:
        mask_names.add(shipper_id, [name])
    # ① 읽기(기존 판독, 메모리에서만 — 저장·행 만들기 없음). 드라이브 폴더 이름을 실제 B/L 번호로 쓰려고 먼저 읽는다
    #    (파일 겉보기 검사(_bls)만으로는 B/L을 못 찾아 'B-L 확인 필요' 폴더가 생기던 문제, HS 12/12)
    docs = _read_only(shipper_id, got)
    bl_no = _doc_bl(docs) or next(iter(bls), "")
    # ② 드라이브 '화주/선적서류/{B/L}'에 저장(→ 저장 뒤 규칙이 다 정해지면 first-import가 이 폴더를 가져와 처리완료로)
    drive = _copy_to_drive(shipper_id, bl_no, got)
    folder = (bl_no or NO_BL_DIR).replace("/", "-")
    kept = _kept(shipper_id)
    shutil.rmtree(kept, ignore_errors=True)
    if not drive.get("ok"):  # 드라이브에 못 넣었으면 PC 안에 두었다가 first-import 때 쓴다
        kept.mkdir(parents=True, exist_ok=True)
        for i, (n, d) in enumerate(got):
            (kept / f"{i}_{Path(n).name}").write_bytes(d)
    # ③ AI 추천
    has_history = any(r.locked for r in work_db.list_rows(shipper_id))
    service.run(shipper_id, docs, [name] if name else [], has_history, bl_no, drive, folder=folder)
    return {
        "bl_no": bl_no,
        "documents": len(docs),
        "doc_types": sorted({d.doc_type for d in docs}),
        "read_warnings": sorted({w for d in docs for w in d.warnings})[:8],
        "drive": drive,
        "setup": service.first_setup(shipper_id),
    }


def _doc_bl(docs: list[ParsedDocument]) -> str:
    """읽은 서류의 B/L 번호(B/L 서류 우선). 다른 영역 내부 함수(a1 rows.build)를 쓰지 않으려 따로 둔다."""
    order = sorted(docs, key=lambda d: d.doc_type != "BL")
    return next((d.bl_no for d in order if d.bl_no), "")


def _drive_folder(shipper_id: str, folder: str) -> str | None:
    """화주 '선적서류' 아래 이름이 folder인 선적 건 폴더 id(서버 안에서만 씀). 없으면 None."""
    own = sources.shipper_shipping_root(shipper_id)
    if not own:
        return None
    items, _ = drive_store.shipment_folders([own])
    hit = [it["folder_id"] for it in items if it["path"] and it["path"][-1] == folder]
    return hit[0] if len(hit) == 1 else None


@router.post("/{shipper_id}/first-import")
def first_import(shipper_id: str) -> dict:
    """규칙이 다 정해진 뒤 첫 선적서류 → 검역 리스트 첫 선적 건 → '처리완료'. 이미 했으면 그 결과를 돌려준다."""
    shippers.get_shipper(shipper_id)
    stored = service.load(shipper_id) or {}
    if not stored.get("ai_flow") or "facts" not in stored:
        raise AppError("invalid_input", "AI로 화주 설정하기에서 올린 첫 선적서류가 없습니다.", 409)
    if stored.get("imported"):
        return {"status": "already", **stored["imported"]}
    try:
        get_rules(shipper_id)
    except SettingsIncomplete as e:
        return {"status": "incomplete", "reason": str(e)}
    service.set_importing(shipper_id, True)
    try:
        return _import(shipper_id, stored)
    finally:
        service.set_importing(shipper_id, False)


def _import(shipper_id: str, stored: dict) -> dict:
    folder = str(stored.get("folder") or "")
    kept = _kept(shipper_id)
    fid = _drive_folder(shipper_id, folder) if folder and drive_store.status()["ok"] else None
    if fid:
        # 기존 '드라이브에서 가져오기' 그대로: 읽기 → 검역 리스트 → 다 읽히면 '처리완료'로 이동
        res = sources.drive_import(shipper_id, [fid], {fid: folder})["results"][0]
        how = "drive"
    elif kept.exists():
        files = sorted(kept.iterdir())
        got = [(f"first/{p.name}", p.name.split("_", 1)[-1], p.read_bytes()) for p in files]
        res = sources.import_files(shipper_id, "upload", folder, got)
        how = "local"
    else:
        return {"status": "not_found", "reason": f"드라이브 '선적서류/{folder}' 폴더를 찾지 못했습니다. "
                "검역 신고 리스트 › 드라이브에서 가져오기로 직접 가져와 주세요."}  # fmt: skip
    if res.get("status") == "failed":
        return {
            "status": "failed",
            "reason": "; ".join(res.get("warnings", [])) or res.get("reason", ""),
        }
    out = {
        "how": how,
        "bl_no": res.get("bl_no", ""),
        "rows": res.get("rows", 0),
        "archived": res.get(
            "archived", ""
        ),  # moved·already·conflict·error (드라이브에서 가져왔을 때만)
        "warnings": res.get("warnings", []),
    }
    service.mark_imported(shipper_id, out)
    shutil.rmtree(kept, ignore_errors=True)
    return {"status": "done", **out}


@router.get("/{shipper_id}/first-setup")
def first_setup(shipper_id: str) -> dict:
    shippers.get_shipper(shipper_id)
    return service.first_setup(shipper_id)
