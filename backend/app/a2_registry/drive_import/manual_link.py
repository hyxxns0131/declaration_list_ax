"""담당자 확정: 모델 ↔ 실적번호 (google-test 전용, LSY 12/04).

서류검사 건이 빌려 쓴 실적번호는 어디에도 자동으로 남지 않는다(유니패스·정보마루·수입신고서 JSON 확인 12/04).
규칙 추측을 보고 담당자가 확정하면 그 실적의 인정 모델에 넣고 근거 MANUAL을 남긴다 → 다음부터 이 모델은 '실적 연결됨'.
지운 뒤 드라이브를 다시 가져와도 확정은 남는다(같은 실적 행에 들어 있으므로). 실적 자체를 새로 만들지는 않는다.
"""

import re

from app.core.errors import AppError
from app.core.schema.fields import Evidence
from app.core.schema.record import Record
from app.core.storage import work_db_more as store

REF = "manual-link"


def _get(record_no: str) -> tuple[Record, str]:
    no = re.sub(r"\D", "", record_no or "")
    got = store.get_record(no) if len(no) == 12 else None
    if not got:
        raise AppError(
            "not_found", f"실적 {record_no}이(가) 등록돼 있지 않습니다. 실적부터 등록하세요.", 404
        )
    return got


def confirm(shipper_id: str, model: str, record_no: str, note: str = "") -> Record:
    rec, sid = _get(record_no)
    m = (model or "").strip().upper()
    if not m:
        raise AppError("bad_request", "모델이 비어 있습니다.", 400)
    if m not in rec.products:
        rec.products.append(m)
    ref = f"{REF}:{m}"
    rec.evidence = [e for e in rec.evidence if e.ref != ref]
    rec.evidence.append(Evidence(source="MANUAL", ref=ref, note=note or f"담당자 확정: {m}"))
    store.save_record(rec, sid or shipper_id)
    return rec


def undo(shipper_id: str, model: str, record_no: str) -> Record:
    """확정 취소. 담당자가 넣은 모델만 뺀다(폴더·유니패스에서 온 모델은 그대로)."""
    rec, sid = _get(record_no)
    m = (model or "").strip().upper()
    ref = f"{REF}:{m}"
    if any(e.ref == ref for e in rec.evidence):
        rec.evidence = [e for e in rec.evidence if e.ref != ref]
        # 폴더 이름으로 들어온 모델은 남긴다. 유니패스 차수로도 들어왔던 모델이면 차수 연결을 다시 하면 돌아온다
        if m not in _auto_models(rec):
            rec.products = [p for p in rec.products if p != m]
        store.save_record(rec, sid or shipper_id)
    return rec


def _auto_models(rec: Record) -> set[str]:
    """폴더 이름 근거 메모에 적힌 모델(자동으로 들어온 모델)."""
    out = set()
    for e in rec.evidence:
        hit = re.search(r"폴더\(([^)]+)\)", e.note)
        if e.ref.startswith("drive-folder") and hit:
            out.add(hit.group(1).upper())
    return out
