"""A2-4 올린 서류를 구글 드라이브에도 저장(이력 확인용). 담당: KHS(예전 YHS) → LSY 작업 12/04 [신규]

탭 2에서 직접 올린 수입신고서·시험성적서를 등록(commit)할 때 드라이브에 사본을 둔다.
- 위치: 쓰기 폴더(연습용 드라이브, DRIVE_WRITE_FOLDER_ID) / 서류 접수 / {화주}기업 / 현품 사진 및 라벨 / {폴더} /
  읽기 전용 접수 드라이브(DRIVE_INBOX_FOLDER_ID)에는 쓰지 않는다(core/storage/drive 규칙 11/30). 폴더 모양은 접수 드라이브와 같게.
- {폴더}: 수입신고서 = 모델명(없으면 실적접수번호), 시험성적서 = 실적접수번호(실적 하나에 묶이는 서류). 둘 다 없으면 '분류 필요'.
- 드라이브에서 가져온 서류(folder 있음)는 이미 드라이브에 있으므로 다시 올리지 않는다.
- 같은 원본(doc_id)은 한 번만 올린다(DATA_DIR/registry_drive_sync.json). 지우기·이동 없음. 이름·값은 로그에 찍지 않는다.

12/10 자료 폴더 구조(HS 1순위, JUJ 작업·KHS 승인): 연결된 화주 폴더 / 현품사진 및 한글표시 사항 / 아래에 저장된
'자료 폴더 검색 기준'대로 둔다(A4 drive_folders.place_reference_file 공개 함수, 화주 이름 하드코딩 없음).
- 모델번호 기준: 수입신고서 → {모델명}/, 시험성적서 → {모델명}/정밀실적 {실적번호} (승인일)/
- 실적번호 기준: 둘 다 → {실적번호}/
- 모델명·실적번호·승인일이 서류에 없거나 시험성적서에 모델이 여러 개면 두지 않고 pending(이유)으로 돌려준다
  → 담당자가 기업 설정 [자료 폴더 정리]에서 지정해 둔다. 같은 이름의 다른 파일이 있으면 덮지 않는다(conflict).
- 접수 드라이브가 읽기 전용(쓰기 폴더가 따로)이면 예전 자리(쓰기 폴더/서류 접수/…)에 그대로 둔다.
"""

import json
import logging
import re
from datetime import date
from pathlib import Path

from app.a3_judge.model_docs.service import shipper_folder_name
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.storage import drive

log = logging.getLogger(__name__)

ROOT = "서류 접수"
DOCS_DIR = "현품 사진 및 라벨"
UNSORTED = "분류 필요"
_BAD = re.compile(r'[\\/:*?"<>|]')


def _clean(name: str) -> str:
    return _BAD.sub("_", (name or "").strip())[:80]


def folder_parts(shipper_id: str, c: dict) -> list[str]:
    """후보 1개의 드라이브 폴더 경로(순수 함수)."""
    if c.get("kind") == "시험성적서":
        key = c.get("receipt_no") or c.get("model")
    else:
        key = c.get("model") or c.get("receipt_no")
    return [ROOT, shipper_folder_name(shipper_id), DOCS_DIR, _clean(str(key or "")) or UNSORTED]


def _seen_path() -> Path:
    return get_settings().data_path / "registry_drive_sync.json"


def _load() -> dict:
    try:
        return json.loads(_seen_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _approved(c: dict) -> date | None:
    try:
        return date.fromisoformat(str(c.get("approved_on") or "")[:10])
    except ValueError:
        return None


def _models_in_json(path: Path) -> list[str]:
    """시험성적서 JSON의 models 목록(여러 모델이 섞였는지 보기용). 못 읽으면 빈 목록."""
    if path.suffix.lower() != ".json":
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    got = data.get("models") if isinstance(data, dict) else None
    return [m for m in got if isinstance(m, str) and m.strip()] if isinstance(got, list) else []


def _place_new(shipper_id: str, c: dict, path: Path) -> dict:
    """새 구조 자리에 두기. 연결 폴더 문제는 AppError 그대로."""
    from app.a4_settings.drive_folders.service import place_reference_file

    kind = str(c.get("kind") or "")
    if kind == "시험성적서" and len({m.strip().upper() for m in _models_in_json(path)}) > 1:
        return {
            "status": "pending",
            "path": "",
            "reason": "시험성적서에 모델이 여러 개",
            "file_id": "",
        }
    return place_reference_file(
        shipper_id,
        kind,
        str(c.get("model") or ""),
        str(c.get("receipt_no") or ""),
        _approved(c),
        drive_name(c, path),
        path.read_bytes(),
    )


def drive_name(c: dict, path: Path) -> str:
    """새로 두는 사본 이름(12/10, 자료 폴더 구조 규칙): '{실적번호} 수입신고서.json' · '{실적번호} 시험성적서.json'.
    확장자는 원본 그대로. 서류에 실적번호(12자리)가 없으면 원래 파일 이름(추측하지 않음). 이미 있는 파일 이름은 바꾸지 않는다."""
    original = str(c.get("filename") or path.name)
    rec = str(c.get("receipt_no") or "").strip()
    kind = str(c.get("kind") or "")
    if not re.fullmatch(r"[0-9]{12}", rec) or kind not in ("수입신고서", "시험성적서"):
        return original
    ext = Path(original).suffix.lower() or path.suffix.lower()
    return f"{rec} {kind}{ext}"


def save_upload(shipper_id: str, candidates: list[dict], local_dir: Path) -> dict:
    """{ok, reason, saved, already, skipped, failed, pending[{kind, reason}], folders}.
    드라이브 쓰기가 안 되면 ok=False + 이유(등록은 그대로)."""
    st = drive.write_status()
    if not st["ok"]:
        return {
            "ok": False,
            "reason": st["reason"],
            "saved": 0,
            "already": 0,
            "skipped": 0,
            "failed": 0,
            "pending": [],
            "folders": [],
        }
    seen = _load()
    saved = skipped = failed = already = 0
    folders: list[str] = []
    pending: list[dict] = []
    reasons: list[str] = []
    legacy = False  # 읽기 전용 접수 드라이브 → 예전 자리
    for c in candidates:
        doc_id = c.get("doc_id") or ""
        if c.get("folder") or not doc_id or doc_id in seen:
            skipped += 1
            continue
        path = next(iter(sorted(local_dir.glob(f"{doc_id}_*"))), None)
        if not path:
            failed += 1
            continue
        res: dict | None = None
        if not legacy:
            try:
                res = _place_new(shipper_id, c, path)
            except AppError as e:
                if e.code != "read_only_drive":
                    failed += 1
                    reasons.append(e.message)
                    continue
                legacy = True
            except Exception as e:  # noqa: BLE001 — 사본 저장 실패가 등록(commit) 응답을 깨지 않게
                failed += 1
                reasons.append(type(e).__name__)
                continue
        if res is None:  # 예전 자리(쓰기 폴더/서류 접수/{화주}/현품 사진 및 라벨/{키}/)
            parts = folder_parts(shipper_id, c)
            out = drive.upload(path, c.get("filename") or path.name, parts)
            res = {
                "status": "saved" if out.get("ok") else "error",
                "path": "/".join(parts),
                "reason": "",
                "file_id": out.get("file_id", ""),
            }
        status = res["status"]
        if status in ("saved", "already"):
            saved += status == "saved"
            already += status == "already"
            seen[doc_id] = res.get("file_id", "")
            folders.append(res["path"].rsplit("/", 1)[0] if not legacy else res["path"])
        elif status == "pending":
            pending.append({"kind": c.get("kind", ""), "reason": res["reason"]})
        else:
            failed += 1
            if res.get("reason"):
                reasons.append(res["reason"])
    if saved or already:
        p = _seen_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")
    log.info(
        "drive_sync: saved=%d already=%d skipped=%d failed=%d pending=%d",
        saved,
        already,
        skipped,
        failed,
        len(pending),
    )
    reason = ""
    if failed:
        reason = f"{failed}개 저장 실패" + (
            f"({'; '.join(dict.fromkeys(reasons))})" if reasons else ""
        )
    elif pending:
        reason = (
            f"{len(pending)}개는 위치를 정하지 못해 두지 않음 - 기업 설정 [자료 폴더 정리]에서 지정"
        )
    return {
        "ok": failed == 0,
        "reason": reason,
        "saved": saved,
        "already": already,
        "skipped": skipped,
        "failed": failed,
        "pending": pending,
        "folders": sorted(set(folders)),
    }
