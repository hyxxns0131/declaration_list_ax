"""정밀검사 실적 → 같은 정밀검사에 같이 신고된 모델 전부 (유니패스 검사검역내역 차수 01, 02 …). google-test 전용(LSY 12/04).

기존 도구 inspection.py (2026-11-06 확인): 신고 품목마다 차수가 따로 있고, 차수를 차례로 조회하면 그 신고의 모델이
모두 나온다 → 시험성적서에 검체 모델만 있어도 같은 신고에 들어간 다른 모델까지 실적 인정 모델로 기록할 수 있다.
live 모드 + UNIPASS_INSPECTION_API_KEY가 있을 때만 동작한다. 추측이 아니라 유니패스 기록이라 실적에 바로 연결한다.
"""

import re
import xml.etree.ElementTree as ET
from collections.abc import Callable

import httpx

from app.a3_judge.history_lookup.model_key import model_from_name
from app.core.config import get_settings
from app.core.schema.fields import Evidence
from app.core.storage import work_db_more as store
from app.core.unipass import client as unipass

MAX_ROUNDS = 60  # 차수 상한(안전장치, 기존 도구 200)
DEFAULT_PREFIXES = ["2BB", "2BD", "2BH", "2CE", "2BC"]  # 기존 도구에서 확인된 통지번호 앞 글자
REF = "unipass-rounds"


def _fetch(ntfc: str, rnd: int) -> ET.Element | None:
    s = get_settings()
    try:
        r = httpx.get(
            unipass.INSPECTION_URL,
            params={
                "crkyCn": s.unipass_inspection_api_key,
                "inscQuanItt": unipass.MFDS_AGENCY,
                "ntfcNo": ntfc,
                "dgcnt": f"{rnd:02d}",
            },
            timeout=s.unipass_timeout_sec,
        )
        r.raise_for_status()
        return ET.fromstring(r.content)
    except (httpx.HTTPError, ET.ParseError):
        return None


def round_names(
    ntfc: str, fetch: Callable[[str, int], ET.Element | None] = _fetch
) -> list[str] | None:
    """통지번호 → 차수별 품명규격(prnmStsz). 조회 실패면 None."""
    out: list[str] = []
    for rnd in range(1, MAX_ROUNDS + 1):
        root = fetch(ntfc, rnd)
        if root is None:
            return None if rnd == 1 else out
        if (root.findtext(".//tCnt") or "0").strip() in ("", "0"):
            break
        name = (root.findtext(".//prnmStsz") or "").strip()
        if name and name not in out:
            out.append(name)
    return out


def ready() -> tuple[bool, str]:
    s = get_settings()
    if s.unipass_mode != "live":
        return False, "UNIPASS_MODE=live일 때만 조회합니다"
    if not s.unipass_inspection_api_key:
        return False, ".env에 UNIPASS_INSPECTION_API_KEY가 없습니다"
    return True, ""


def link_round_models(
    shipper_id: str,
    fetch: Callable[[str, int], ET.Element | None] = _fetch,
    find: Callable[[str, list[str]], dict | None] = unipass.find_approval,
    force: bool = False,
) -> dict:
    """화주 실적마다 차수 조회 → 모델 추가. 한 번 조회한 실적은 건너뛴다(force면 다시).
    돌려주는 값: {ok, reason, checked, added: {실적번호: [모델]}, failed: [실적번호]}"""
    ok, why = ready()
    if not ok and fetch is _fetch:
        return {"ok": False, "reason": why, "checked": 0, "added": {}, "failed": []}
    recs = store.list_records(shipper_id)
    prefixes = list(dict.fromkeys([r.ntfc_no[:3] for r, _ in recs if r.ntfc_no] + DEFAULT_PREFIXES))
    out: dict = {"ok": True, "reason": "", "checked": 0, "added": {}, "failed": []}
    for rec, sid in recs:
        if not force and any(e.ref.startswith(REF) for e in rec.evidence):
            continue
        if not re.fullmatch(r"\d{12}", rec.record_no):
            continue
        ntfc = rec.ntfc_no
        if not ntfc:
            info = find(rec.record_no, prefixes)
            if not info:
                out["failed"].append(rec.record_no)
                continue
            ntfc = rec.ntfc_no = info["ntfc"]
            rec.approved_on = rec.approved_on or info.get("approved") or None
            rec.applied_on = rec.applied_on or info.get("applied") or None
        names = round_names(ntfc, fetch)
        if names is None:
            out["failed"].append(rec.record_no)
            continue
        out["checked"] += 1
        new = []
        for n in names:
            m = model_from_name(n) or re.sub(r"\s+", " ", n).strip().upper()
            if m and m not in rec.products:
                rec.products.append(m)
                new.append(m)
        rec.evidence = [e for e in rec.evidence if not e.ref.startswith(REF)]
        rec.evidence.append(
            Evidence(
                source="UNIPASS",
                ref=f"{REF}:{ntfc}",
                note=f"유니패스 검사검역내역 {ntfc} 차수 {len(names)}개 품목",
            )
        )
        store.save_record(rec, sid)
        if new:
            out["added"][rec.record_no] = new
    return out
