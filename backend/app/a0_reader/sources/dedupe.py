"""같은 서류(원본 sha256)가 두 번 들어온 것 정리 (HS 결정 11/30 "서류는 중복되는게 있으면 안 돼"). 담당: KHS [신규]

- 같은 원본 파일에서 나온 같은 종류 서류가 여러 개면 가장 먼저 들어온 것 하나만 남긴다(값·근거·final_value는
  행에 있으므로 그대로). 지우는 서류를 가리키던 행은 남긴 서류를 가리키게 바꾼다.
- 지우기 전에 DATA_DIR/backup/<시각>_before_dedupe/ 에 app.db 사본과 지운 서류 JSON을 둔다(되살릴 수 있게).
- 승인된 행이 걸린 서류는 지우지 않는다.
"""

import json
import shutil
import time
from collections import defaultdict

from app.a0_reader.sources import tags
from app.core.config import get_settings
from app.core.storage import local_db, work_db, work_db_more


def find_duplicates(shipper_id: str) -> list[tuple[str, list[str]]]:
    """[(남길 doc_id, [지울 doc_id…])] — (원본 sha256, 서류 종류)가 같은 서류 묶음."""
    shas = tags.doc_shas(shipper_id=shipper_id)
    with local_db.transaction() as conn:
        rows = conn.execute(
            "select doc_id, doc_type, created_at, rowid from documents where shipper_id = ?",
            (shipper_id,),
        ).fetchall()
    groups: dict[tuple[str, str], list] = defaultdict(list)
    for r in rows:
        sha = shas.get(r["doc_id"])
        if sha:
            groups[(sha, r["doc_type"])].append(r)
    out = []
    for docs in groups.values():
        if len(docs) < 2:
            continue
        docs.sort(key=lambda r: (r["created_at"], r["rowid"]))  # 먼저 들어온 것이 남는다
        out.append((docs[0]["doc_id"], [d["doc_id"] for d in docs[1:]]))
    return out


def remove_duplicates(shipper_id: str, dry_run: bool = False) -> dict:
    dups = find_duplicates(shipper_id)
    drop = {d: keep for keep, ds in dups for d in ds}
    rows = work_db.list_rows(shipper_id)
    locked = {d for r in rows if r.locked for d in r.source_doc_ids if d in drop}
    for d in locked:
        drop.pop(d)
    before = _count(shipper_id)
    if dry_run or not drop:
        return {"documents_before": before, "to_delete": len(drop), "locked_skipped": len(locked)}
    stamp = time.strftime("%Y%m%d_%H%M%S")
    bdir = get_settings().data_path / "backup" / f"{stamp}_before_dedupe"
    bdir.mkdir(parents=True, exist_ok=True)
    db_path = get_settings().path(get_settings().local_db_path)
    if db_path.exists():
        shutil.copy2(db_path, bdir / "app.db")
    (bdir / f"{shipper_id}_deleted_documents.json").write_text(
        json.dumps(
            work_db_more.document_rows_raw(sorted(drop)), ensure_ascii=False, indent=1, default=str
        ),
        encoding="utf-8",
    )
    changed = []
    for r in rows:
        if r.locked or not any(d in drop for d in r.source_doc_ids):
            continue
        new_ids: list[str] = []
        for d in r.source_doc_ids:
            k = drop.get(d, d)
            if k not in new_ids:
                new_ids.append(k)
        r.source_doc_ids = new_ids
        changed.append(r)
    if changed:
        work_db.save_rows(changed)
    work_db_more.delete_documents(sorted(drop))
    local_db.audit("dedupe", shipper_id, f"deleted={len(drop)} rows_repointed={len(changed)}")
    return {
        "documents_before": before,
        "documents_after": _count(shipper_id),
        "deleted": len(drop),
        "rows_repointed": len(changed),
        "locked_skipped": len(locked),
        "backup": bdir.name,
    }


def _count(shipper_id: str) -> int:
    with local_db.transaction() as conn:
        return conn.execute(
            "select count(*) from documents where shipper_id = ?", (shipper_id,)
        ).fetchone()[0]
