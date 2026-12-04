"""수입신고서 접수번호(12자리) → 관세청 유니패스 '검사검역내역' 조회 시험 (google-test 전용, LSY 12/04).

기존 도구 inspection.find_notice 규칙으로 통지번호를 추측해(앞 3글자 + 연도 + 숫자 1자 + 뒤 8자리)
맞는 번호를 찾으면 응답의 **모든 칸(태그: 값)**을 그대로 보여 준다.
→ 서류검사 신고 응답 안에 빌려 쓴 정밀검사 실적번호(12자리)가 들어 있는지 눈으로 확인하는 용도.

실행 (backend 폴더에서, .env에 UNIPASS_INSPECTION_API_KEY 필요):
    python scripts/lookup_inspection.py 202600000001 [202300000002 ...]
    python scripts/lookup_inspection.py 202600000001 --prefix 2BB 2BD --max 60
인증키는 화면에 찍지 않는다. 결과에 업체명이 나올 수 있으니 공유할 때 가린다.
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import xml.etree.ElementTree as ET  # noqa: E402

import httpx  # noqa: E402

from app.core.config import get_settings  # noqa: E402
from app.core.unipass.client import INSPECTION_URL, MFDS_AGENCY, notice_candidates  # noqa: E402

DEFAULT_PREFIXES = ["2BB", "2BD", "2BH", "2CE", "2BC"]  # 기존 도구에서 확인된 통지번호 앞 글자


def ask(key: str, ntfc: str) -> ET.Element | None:
    r = httpx.get(
        INSPECTION_URL,
        params={"crkyCn": key, "inscQuanItt": MFDS_AGENCY, "ntfcNo": ntfc, "dgcnt": "01"},
        timeout=20,
    )
    r.raise_for_status()
    return ET.fromstring(r.content)


def dump(root: ET.Element) -> None:
    for el in root.iter():
        text = (el.text or "").strip()
        if text:
            mark = "  ← 12자리 번호" if re.search(r"(?<!\d)\d{12}(?!\d)", text) else ""
            print(f"    {el.tag}: {text}{mark}")


def main() -> int:
    ap = argparse.ArgumentParser(description="접수번호로 유니패스 검사검역내역 조회(모든 칸 출력)")
    ap.add_argument("receipt_nos", nargs="+", help="수입신고서 접수번호 12자리")
    ap.add_argument("--prefix", nargs="*", default=DEFAULT_PREFIXES, help="통지번호 앞 3글자 후보")
    ap.add_argument("--max", type=int, default=50, help="번호 1개당 최대 호출 수")
    a = ap.parse_args()
    key = get_settings().unipass_inspection_api_key
    if not key:
        print(".env에 UNIPASS_INSPECTION_API_KEY가 없습니다.")
        return 1
    for no in a.receipt_nos:
        print(f"[{no}]")
        cands = notice_candidates(no.strip(), a.prefix)
        if not cands:
            print("  12자리 숫자가 아닙니다.")
            continue
        found = False
        for i, ntfc in enumerate(cands[: a.max], 1):
            try:
                root = ask(key, ntfc)
            except (httpx.HTTPError, ET.ParseError) as e:
                print(f"  조회 실패({type(e).__name__}) — 네트워크·키 확인")
                break
            msg = (root.findtext(".//ntceInfo") or "").strip()
            if msg and re.search(r"인증|crky|키", msg):
                print(f"  인증 오류: {msg}")
                break
            if (root.findtext(".//tCnt") or "0").strip() in ("", "0"):
                continue
            print(f"  찾음: 통지번호 {ntfc} ({i}번째 시도)")
            dump(root)
            found = True
            break
        if not found:
            print(
                f"  못 찾음: 통지번호 후보 {min(len(cands), a.max)}개 모두 결과 없음 (--prefix로 앞 글자 추가 가능)"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
