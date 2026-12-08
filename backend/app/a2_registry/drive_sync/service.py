"""A2-4 올린 서류를 구글 드라이브에도 저장(이력 확인용). 담당: KHS(예전 YHS) → LSY 작업 12/04 [신규]

탭 2에서 직접 올린 수입신고서·시험성적서를 등록(commit)할 때 드라이브에 사본을 둔다.
- 위치: 쓰기 폴더(연습용 드라이브, DRIVE_WRITE_FOLDER_ID) / 서류 접수 / {화주}기업 / 현품 사진 및 라벨 / {폴더} /
  읽기 전용 접수 드라이브(DRIVE_INBOX_FOLDER_ID)에는 쓰지 않는다(core/storage/drive 규칙 11/30). 폴더 모양은 접수 드라이브와 같게.
- {폴더}: 수입신고서 = 모델명(없으면 실적접수번호), 시험성적서 = 실적접수번호(실적 하나에 묶이는 서류). 둘 다 없으면 '분류 필요'.
- 드라이브에서 가져온 서류(folder 있음)는 이미 드라이브에 있으므로 다시 올리지 않는다.
- 같은 원본(doc_id)은 한 번만 올린다(DATA_DIR/registry_drive_sync.json). 지우기·이동 없음. 이름·값은 로그에 찍지 않는다.
"""

import json
import logging
import re
from pathlib import Path

from app.a3_judge.model_docs.service import shipper_folder_name
from app.core.config import get_settings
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


def save_upload(shipper_id: str, candidates: list[dict], local_dir: Path) -> dict:
    """{ok, reason, saved, skipped, failed, folders}. 드라이브 쓰기가 안 되면 ok=False + 이유(등록은 그대로)."""
    st = drive.write_status()
    if not st["ok"]:
        return {
            "ok": False,
            "reason": st["reason"],
            "saved": 0,
            "skipped": 0,
            "failed": 0,
            "folders": [],
        }
    seen = _load()
    saved = skipped = failed = 0
    folders: list[str] = []
    for c in candidates:
        doc_id = c.get("doc_id") or ""
        if c.get("folder") or not doc_id or doc_id in seen:
            skipped += 1
            continue
        path = next(iter(sorted(local_dir.glob(f"{doc_id}_*"))), None)
        if not path:
            failed += 1
            continue
        parts = folder_parts(shipper_id, c)
        out = drive.upload(path, c.get("filename") or path.name, parts)
        if out.get("ok"):
            saved += 1
            seen[doc_id] = out.get("file_id", "")
            folders.append("/".join(parts))
        else:
            failed += 1
    if saved:
        p = _seen_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(seen, ensure_ascii=False), encoding="utf-8")
    log.info("drive_sync: saved=%d skipped=%d failed=%d", saved, skipped, failed)
    return {
        "ok": failed == 0,
        "reason": "" if failed == 0 else f"{failed}개 저장 실패",
        "saved": saved,
        "skipped": skipped,
        "failed": failed,
        "folders": sorted(set(folders)),
    }
