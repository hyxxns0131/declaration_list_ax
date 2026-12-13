"""수입신고서 접수번호(12자리) → 수입식품정보마루 상세 페이지의 모든 칸 출력 (google-test 전용, LSY 12/04).

서류검사 신고 건 상세에 빌려 쓴 정밀검사 실적번호 칸이 있는지 눈으로 확인하는 용도.
사이트 내부 주소(공식 API 아님)라 모양이 바뀌면 빈 결과가 나온다. 결과에 업체명이 나올 수 있으니 공유할 때 가린다.

실행 (backend 폴더에서, 인증키 필요 없음):
    python scripts/lookup_impfood.py 202600000001 [202300000002 ...]
    python scripts/lookup_impfood.py 202600000001 --html out.html   # 페이지 원본 저장(칸으로 안 잡히는 글자 확인용)
"""

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx  # noqa: E402

from app.a2_registry.drive_import.mfds_detail import (  # noqa: E402
    DETAIL_URL,
    LIST_URL,
    USER_AGENT,
    parse_detail,
)

TWELVE = re.compile(r"(?<!\d)\d{12}(?!\d)")


def main() -> int:
    ap = argparse.ArgumentParser(description="정보마루 상세 페이지 모든 칸 출력")
    ap.add_argument("receipt_nos", nargs="+")
    ap.add_argument("--html", default="", help="첫 번호의 페이지 원본을 이 파일로 저장")
    a = ap.parse_args()
    for i, no in enumerate(a.receipt_nos):
        no = no.strip()
        print(f"[{no}]")
        try:
            r = httpx.get(
                DETAIL_URL,
                params={"rcno": no},
                headers={"User-Agent": USER_AGENT, "Referer": LIST_URL},
                timeout=20,
            )
            r.raise_for_status()
        except httpx.HTTPError as e:
            print(f"  조회 실패({type(e).__name__}) — 네트워크 확인")
            continue
        if i == 0 and a.html:
            Path(a.html).write_text(r.text, encoding="utf-8")
            print(f"  페이지 원본 저장: {a.html}")
        fields = parse_detail(r.text)
        if not fields:
            print("  칸을 못 읽음(번호 없음 또는 페이지 모양 바뀜)")
        for k, v in fields.items():
            mark = "  ← 12자리 번호" if TWELVE.search(v) and no not in v else ""
            print(f"    {k}: {v}{mark}")
        text = re.sub(r"<[^>]+>", " ", r.text)
        others = sorted(set(TWELVE.findall(text)) - {no})
        print(f"  페이지 전체에서 보인 다른 12자리 번호: {', '.join(others) or '없음'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
