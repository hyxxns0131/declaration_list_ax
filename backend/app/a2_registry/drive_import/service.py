"""드라이브 '현품 사진 및 라벨' 폴더의 수입신고서 JSON·시험성적서 → 등록(products·records). google-test 브랜치 전용(PR 안 함, LSY 12/04).

위치: 서류 접수(DRIVE_INBOX_FOLDER_ID) / {화주 폴더} / 현품 사진 및 라벨 / {모델명 또는 실적접수번호} / ...
- A사: 모델명 폴더마다 수입신고서.json. B사: 실적접수번호 폴더마다 수입신고서.json + 시험성적서.
- 드라이브는 읽기만(쓰기·이동·삭제 없음). 기존 기능 2 판독·등록 함수(create_upload·commit_upload)를 그대로 쓴다.
- 이미 가져온 파일(드라이브 파일 id + 수정 시각)은 DATA_DIR/registry_drive_import.json에 적어 두고 다시 넣지 않는다.
- 파일 이름·값은 로그에 찍지 않는다(개수만).
"""

import json
import logging

from app.a2_registry.upload.service import commit_upload, create_upload
from app.a3_judge.model_docs.service import shipper_folder_names
from app.core.config import get_settings
from app.core.storage import drive, google_auth

log = logging.getLogger(__name__)

DOCS_DIRS = ["현품 사진 및 라벨", "현품사진 및 라벨", "현품사진 및 한글표시 사항"]
MAX_DEPTH = 3  # 화주 폴더 / 자료 폴더 / 모델(실적) 폴더 / 하위 폴더(정밀실적 등)


def _kind(name: str) -> str | None:
    n = name.replace(" ", "")
    low = n.lower()
    if low.endswith(".json"):
        if "수입신고서" in n:
            return "수입신고서"
        if "시험성적서" in n or "검사성적서" in n:
            return "시험성적서"
        return None
    if low.endswith(".pdf") and ("시험성적서" in n or "검사성적서" in n):
        return "시험성적서"
    return None


def _seen_path():
    return get_settings().data_path / "registry_drive_import.json"


def _load_seen() -> dict[str, str]:
    p = _seen_path()
    try:
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        return {}


def _save_seen(seen: dict[str, str]) -> None:
    _seen_path().write_text(json.dumps(seen, ensure_ascii=False, indent=1), encoding="utf-8")


def _find(parent: str, names: list[str], h: dict[str, str]) -> dict | None:
    kids = [k for k in drive.list_children(parent, h) if k.get("mimeType") == drive.FOLDER_MIME]
    for want in names:
        for k in kids:
            if k.get("name") == want:
                return k
    return None


def _walk(folder_id: str, h: dict[str, str], depth: int = 0) -> list[dict]:
    out: list[dict] = []
    for k in drive.list_children(folder_id, h):
        if k.get("mimeType") == drive.FOLDER_MIME:
            if depth < MAX_DEPTH:
                out += _walk(k["id"], h, depth + 1)
        elif _kind(str(k.get("name", ""))):
            out.append(k)
    return out


def import_from_drive(shipper_id: str, known: set[str], force: bool = False) -> dict:
    """{ok, reason, found, new, products, records, skipped, upload_id}. 연결·폴더 없으면 ok=False + 이유."""
    st = drive.status()
    h = google_auth.headers()
    if not st.get("ok") or not h:
        return {"ok": False, "reason": "구글 드라이브 연결 필요(연결 설정에서 로그인)"}
    root = get_settings().drive_inbox_folder_id
    if not root:
        return {"ok": False, "reason": "DRIVE_INBOX_FOLDER_ID가 .env에 없습니다"}
    shipper = _find(root, shipper_folder_names(shipper_id), h)
    if not shipper:
        return {"ok": False, "reason": "서류 접수 폴더에 이 화주 폴더가 없습니다"}
    docs = _find(shipper["id"], DOCS_DIRS, h)
    if not docs:
        return {"ok": False, "reason": f"화주 폴더에 '{DOCS_DIRS[0]}' 폴더가 없습니다"}
    files = _walk(docs["id"], h)
    seen = {} if force else _load_seen()
    todo = [f for f in files if seen.get(f["id"]) != f.get("modifiedTime", "1")]
    got: list[tuple[str, bytes]] = []
    for f in todo:
        d = drive.download_doc(f)
        if d:
            got.append(d)
    out = {
        "ok": True,
        "reason": "",
        "found": len(files),
        "new": len(got),
        "products": 0,
        "records": [],
        "skipped": [],
        "doc_only": 0,
        "upload_id": "",
    }
    if not got:
        return out
    body = create_upload(shipper_id, got, known)
    res = commit_upload(body["upload_id"], [])
    seen = _load_seen()
    for f in todo:
        seen[f["id"]] = f.get("modifiedTime", "1")
    _save_seen(seen)
    log.info("drive import %s: %d files, %d products", shipper_id, len(got), res["products"])
    out.update(
        products=res["products"],
        records=res["records"],
        skipped=res["skipped"],
        doc_only=res.get("doc_only", 0),
        upload_id=body["upload_id"],
    )
    return out
