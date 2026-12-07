"""실적 관리 빈 칸 채우기(HS 요청 12/07). 담당: KHS

근거가 있는 값만 넣는다(AGENTS 0-5). 이미 있는 값은 덮지 않는다.
- 신청일: 유니패스 검사검역내역(실적접수번호 → 통지번호, live 모드에서만). 근거 UNIPASS.
- 검체 재질·색상(검체가 하나도 없을 때만): 이 실적번호를 쓴 검역이력 행의 재질·색상(B사 색상 칸). 근거 HISTORY.
  원래 출처는 시험성적서다. 성적서를 등록하면 그 값이 들어간다(upload/service).
- 부품은 검역이력에 없다 → 비워 두고 화면에 '확인 필요'.
유니패스에서 못 찾은 실적은 하루 동안 다시 묻지 않는다(한 번에 최대 40번 묻기 때문).
"""

import re

from app.a2_registry.records import service as records
from app.core.config import get_settings
from app.core.schema.fields import Evidence
from app.core.schema.history import C_MATERIAL, C_RECORD, COLOR_COLUMN, HistoryRow
from app.core.schema.record import Record, SamplePart
from app.core.storage import work_db
from app.core.storage import work_db_more as store
from app.core.unipass import client as unipass

DEFAULT_PREFIXES = ["2BB", "2BD", "2BH", "2CE", "2BC"]  # 기존 도구에서 확인된 통지번호 앞 글자
MISS_KEY = "inspection-miss:"
MISS_HOURS = 24


def _split(text: str) -> list[str]:
    return [x.strip() for x in re.split(r"[,\n]", text or "") if x.strip()]


def rows_by_record(rows: list[HistoryRow]) -> dict[str, list[HistoryRow]]:
    out: dict[str, list[HistoryRow]] = {}
    for r in rows:
        for no in re.findall(r"\d{12}", r.text(C_RECORD)):
            out.setdefault(no, []).append(r)
    return out


def parts_from_history(rows: list[HistoryRow]) -> list[SamplePart]:
    """검역이력 행 → 검체(재질마다 1개). 색상은 행들의 색상을 모아 모든 검체에. 순수 함수."""
    mats = list(dict.fromkeys(m for r in rows for m in _split(r.text(C_MATERIAL))))
    colors = ", ".join(dict.fromkeys(c for r in rows for c in _split(r.text(COLOR_COLUMN))))
    return [SamplePart(material=m, color=colors) for m in mats]


def _prefixes() -> list[str]:
    known = [r.ntfc_no[:3] for r, _ in store.list_records() if r.ntfc_no]
    return list(dict.fromkeys(known + DEFAULT_PREFIXES))


def _approval(record_no: str, prefixes: list[str]) -> dict | None:
    if store.cache_get(MISS_KEY + record_no, max_age_hours=MISS_HOURS):
        return None
    info = unipass.find_approval(record_no, prefixes)
    if info is None and get_settings().unipass_mode == "live":
        store.cache_put(MISS_KEY + record_no, True)
    return info


def fill_record(rec: Record, rows: list[HistoryRow], prefixes: list[str] | None) -> list[str]:
    """rec을 고친다. 돌려주는 값: 채운 칸 이름. prefixes=None이면 유니패스를 부르지 않는다."""
    done: list[str] = []
    if not rec.applied_on and prefixes is not None and re.fullmatch(r"\d{12}", rec.record_no):
        info = _approval(rec.record_no, prefixes)
        if info and info.get("applied"):
            rec.applied_on = info["applied"]
            rec.approved_on = rec.approved_on or info.get("approved") or None
            rec.ntfc_no = rec.ntfc_no or info.get("ntfc", "")
            rec.evidence.append(
                Evidence(
                    source="UNIPASS",
                    ref=f"inspection:{info.get('ntfc', '')}",
                    note="신청일: 유니패스 검사검역내역",
                )
            )
            done.append("신청일")
    if not rec.sample_parts and rows:
        parts = parts_from_history(rows)
        if parts:
            rec.sample_parts = parts
            rec.evidence.append(
                Evidence(
                    source="HISTORY",
                    ref=f"record:{rec.record_no}",
                    note="검체 재질·색상: 이 실적을 쓴 검역이력 행(시험성적서 확인 필요)",
                )
            )
            done.append("검체 재질")
            if any(p.color for p in parts):
                done.append("색상")
    return done


def fill_blanks(shipper_id: str, use_unipass: bool = True) -> dict:
    """{filled: {실적번호: [칸…]}, checked}. 바뀐 실적만 저장한다."""
    by_no = rows_by_record(work_db.list_rows(shipper_id))
    prefixes = _prefixes() if use_unipass else None
    filled: dict[str, list[str]] = {}
    recs = store.list_records(shipper_id)
    for rec, sid in recs:
        done = fill_record(rec, by_no.get(rec.record_no, []), prefixes)
        if done:
            records.save(rec, sid)
            filled[rec.record_no] = done
    return {"filled": filled, "checked": len(recs)}
