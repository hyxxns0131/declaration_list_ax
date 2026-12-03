"""서류 출처 표시: 구글 드라이브 · 직접 올림 · DB (HS 요청 11/30, 검역 리스트 ①②③). 담당: KHS [신규]

서류(documents)마다 출처를 따로 적지 않고, 저장된 원본 파일의 내용 해시(sha256)를 가져오기 기록(imports)과 맞춰 정한다.
- 같은 파일이 여러 곳에서 들어왔으면 drive > upload > db 순서로 하나만 보인다. 그래서 DB로 먼저 들어온 서류도
  드라이브에서 같은 파일을 가져오면(건너뛰어도) 출처가 '구글 드라이브'로 바뀐다. 추출값·근거·final_value는 그대로다.
- 기록이 없는 예전 서류는 'unknown'(화면: 출처 기록 없음).
"""

import hashlib
from pathlib import Path

from app.core.config import get_settings
from app.core.storage import local_db

PRIORITY = ("drive", "upload", "db")
UNKNOWN = "unknown"

# (경로, 크기, 수정 시각) → sha256. 같은 파일을 매번 다시 읽지 않게
_SHA_CACHE: dict[tuple[str, int, int], str] = {}


def file_sha(path: Path) -> str:
    try:
        if not path.is_file():
            return ""
        st = path.stat()
    except OSError:
        return ""
    key = (str(path), st.st_size, st.st_mtime_ns)
    got = _SHA_CACHE.get(key)
    if got is None:
        got = hashlib.sha256(path.read_bytes()).hexdigest()
        _SHA_CACHE[key] = got
    return got


def best(sources: set[str]) -> str:
    for s in PRIORITY:
        if s in sources:
            return s
    return UNKNOWN


def _sources_by_sha(shipper_id: str | None) -> dict[str, set[str]]:
    sql = "select sha256, source from imports"
    args: tuple = ()
    if shipper_id:
        sql += " where shipper_id = ?"
        args = (shipper_id,)
    out: dict[str, set[str]] = {}
    with local_db.transaction() as conn:
        for r in conn.execute(sql, args).fetchall():
            out.setdefault(r["sha256"], set()).add(r["source"])
    return out


def doc_shas(doc_ids: list[str] | None = None, shipper_id: str | None = None) -> dict[str, str]:
    """{doc_id: 원본 파일 sha256}"""
    base = get_settings().data_path
    sql, args = "select doc_id, file_path from documents", []
    where = []
    if shipper_id:
        where.append("shipper_id = ?")
        args.append(shipper_id)
    if doc_ids is not None:
        if not doc_ids:
            return {}
        where.append(f"doc_id in ({','.join('?' * len(doc_ids))})")
        args += doc_ids
    if where:
        sql += " where " + " and ".join(where)
    with local_db.transaction() as conn:
        rows = conn.execute(sql, args).fetchall()
    return {r["doc_id"]: file_sha(base / r["file_path"]) for r in rows}


def doc_sources(doc_ids: list[str] | None = None, shipper_id: str | None = None) -> dict[str, str]:
    """{doc_id: drive | upload | db | unknown}"""
    shas = doc_shas(doc_ids, shipper_id)
    by_sha = _sources_by_sha(shipper_id)
    return {d: best(by_sha.get(sha, set())) if sha else UNKNOWN for d, sha in shas.items()}
