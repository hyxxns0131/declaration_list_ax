"""B/L(또는 화물관리번호) → 유니패스에서 식약처 관련 기록을 끝까지 따라가며 모든 칸 출력 (google-test 전용, LSY 12/04).

서류검사 신고 건이 빌려 쓴 정밀검사 실적번호가 유니패스 어딘가에 있는지 찾는 용도. 기존 도구 progress.py 흐름과 같다.
  ① 화물진행정보(B/L → 화물관리번호, 식품 처리 이벤트의 신고번호)
  ② 이벤트 번호가 '11-통지번호-차수'면 → 검사검역내역(차수 01, 02 … 끝까지)
     그 밖의 번호(예: 4238026003T9C)면 → 통관단일창구 신청서 처리이력(API025)
모든 단계에서 응답 칸을 전부 찍고, 12자리 번호가 있으면 표시한다. 인증키는 찍지 않는다.

필요한 .env: UNIPASS_CARGO_API_KEY, UNIPASS_INSPECTION_API_KEY, UNIPASS_REQ_STATUS_API_KEY
실행 (backend 폴더에서):
    python scripts/trace_unipass.py --bl <B/L번호> [--year 2025]
    python scripts/trace_unipass.py --cargo <화물관리번호>
결과에 업체명이 나올 수 있으니 공유할 때 가린다.
"""

import argparse
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from app.core.unipass.client import BASE, CARGO_URL, INSPECTION_URL, MFDS_AGENCY  # noqa: E402

REQ_URL = f"{BASE}/apfmPrcsStusQry/retrieveApfmPrcsStus"  # 기존 도구 progress.REQ_STATUS_URL
NOTICE = re.compile(r"^(\d{2})-([0-9A-Z]+)-(\d+)$")  # '11-2BC2026300768485-01' = 기관-통지번호-차수
TWELVE = re.compile(r"(?<!\d)\d{12}(?!\d)")


def env(name: str) -> str:
    if os.getenv(name):
        return os.environ[name]
    p = Path(__file__).resolve().parents[2] / ".env"
    for line in p.read_text(encoding="utf-8").splitlines() if p.exists() else []:
        k, _, v = line.partition("=")
        if k.strip() == name:
            return v.strip().strip('"').strip("'")
    return ""


def get(url: str, params: dict) -> ET.Element:
    r = httpx.get(url, params=params, timeout=20)
    r.raise_for_status()
    return ET.fromstring(r.content)


def dump(root: ET.Element, indent: str = "    ") -> None:
    for el in root.iter():
        t = (el.text or "").strip()
        if t:
            mark = "  ← 12자리 번호" if TWELVE.search(t) else ""
            print(f"{indent}{el.tag}: {t}{mark}")


def cargo(args, key: str) -> ET.Element | None:
    if args.cargo:
        return get(CARGO_URL, {"crkyCn": key, "cargMtNo": args.cargo})
    years = [args.year] if args.year else [date.today().year - i for i in range(4)]
    for y in years:
        for f in ("hblNo", "mblNo"):
            root = get(CARGO_URL, {"crkyCn": key, f: args.bl, "blYy": str(y)})
            first = root.findtext(".//cargMtNo")
            if (root.findtext(".//tCnt") or "0").strip() not in ("", "0") or first:
                if (root.findtext(".//ntceInfo") or "").startswith("[N00]") and first:
                    root = get(CARGO_URL, {"crkyCn": key, "cargMtNo": first})
                return root
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--bl")
    g.add_argument("--cargo")
    ap.add_argument("--year", type=int)
    ap.add_argument("--all-events", action="store_true", help="식품 아닌 이벤트 칸도 모두 출력")
    a = ap.parse_args()
    ck, ik, rk = (
        env(n)
        for n in (
            "UNIPASS_CARGO_API_KEY",
            "UNIPASS_INSPECTION_API_KEY",
            "UNIPASS_REQ_STATUS_API_KEY",
        )
    )
    if not ck:
        print(".env에 UNIPASS_CARGO_API_KEY가 없습니다.")
        return 1
    try:
        root = cargo(a, ck)
    except (httpx.HTTPError, ET.ParseError) as e:
        print(f"화물진행정보 조회 실패({type(e).__name__})")
        return 1
    if root is None:
        print("화물진행정보: 못 찾음")
        return 0
    print("① 화물진행정보 — 식약처(식품) 관련 이벤트")
    nos: list[str] = []
    for d in root.findall(".//cargCsclPrgsInfoDtlQryVo"):
        kind = (d.findtext("cargTrcnRelaBsopTpcd") or "").strip()
        if "식품" not in kind and not a.all_events:
            continue
        print(f"  - {kind}")
        dump(d)
        no = (d.findtext("dclrNo") or "").strip()
        if no and "식품" in kind and no not in nos:
            nos.append(no)
    if not nos:
        print("  식품 이벤트 없음 (--all-events로 전체 이벤트 확인 가능)")
    for no in nos:
        m = NOTICE.match(no)
        if m:
            print(f"\n② 검사검역내역 — 통지번호 {m.group(2)} (차수 01부터 끝까지)")
            if not ik:
                print("  .env에 UNIPASS_INSPECTION_API_KEY가 없어 건너뜀")
                continue
            for rnd in range(1, 60):
                r = get(
                    INSPECTION_URL,
                    {
                        "crkyCn": ik,
                        "inscQuanItt": m.group(1) or MFDS_AGENCY,
                        "ntfcNo": m.group(2),
                        "dgcnt": f"{rnd:02d}",
                    },
                )
                if (r.findtext(".//tCnt") or "0").strip() in ("", "0"):
                    print(f"  차수 {rnd:02d}: 없음 → 끝")
                    break
                print(f"  차수 {rnd:02d}")
                dump(r)
        else:
            print(f"\n② 신청서 처리이력 — 신청번호 {no}")
            if not rk:
                print("  .env에 UNIPASS_REQ_STATUS_API_KEY가 없어 건너뜀")
                continue
            dump(get(REQ_URL, {"crkyCn": rk, "reqRqstNo": no}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
