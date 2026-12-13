"""수입식품정보마루 상세(실적접수번호 1건) → 신고필증발급일자. google-test 브랜치 전용(PR 안 함, LSY 12/04).

LSY의 lookup_hist.py(fetch_detail_by_rcno)와 같은 주소·같은 읽는 법. 공식 공개 API가 아니라 사이트 내부 주소라
모양이 바뀌면 빈 값이 온다 → 부르는 쪽은 "확인 필요"로 둔다. 실패해도 예외를 밖으로 내지 않는다.
구분이 '기구또는용기.포장'이 아니면 쓰지 않는다(다른 품목 번호 섞임 방지).
"""

import re
from html.parser import HTMLParser

import httpx

DETAIL_URL = "https://impfood.mfds.go.kr/CFCCC01F03"
LIST_URL = "https://impfood.mfds.go.kr/CFCCC01F01/getList"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
CATEGORY = "기구또는용기.포장"


class _DetailParser(HTMLParser):
    """상세 페이지의 th/td 쌍."""

    def __init__(self) -> None:
        super().__init__()
        self._in_th = self._in_td = False
        self._buf: list[str] = []
        self._last_th = ""
        self.fields: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if tag == "tr":
            self._last_th = ""
        elif tag == "th" and a.get("scope") != "col":
            self._in_th, self._buf = True, []
        elif tag == "td" and self._last_th:
            self._in_td, self._buf = True, []

    def handle_endtag(self, tag: str) -> None:
        if tag == "th" and self._in_th:
            self._in_th = False
            self._last_th = " ".join("".join(self._buf).split())
        elif tag == "td" and self._in_td:
            self._in_td = False
            val = " ".join("".join(self._buf).split())
            if self._last_th and self._last_th not in self.fields and val:
                self.fields[self._last_th] = val
            self._last_th = ""

    def handle_data(self, data: str) -> None:
        if self._in_th or self._in_td:
            self._buf.append(data)


def parse_detail(html: str) -> dict[str, str]:
    p = _DetailParser()
    p.feed(html)
    p.close()
    return p.fields


def accepted_date(record_no: str, timeout: int = 15) -> str:
    """실적접수번호 → 신고필증발급일자(YYYY-MM-DD). 못 찾거나 구분이 다르면 ""."""
    if not re.fullmatch(r"\d{12}", record_no or ""):
        return ""
    try:
        r = httpx.get(
            DETAIL_URL,
            params={"rcno": record_no},
            headers={"User-Agent": USER_AGENT, "Referer": LIST_URL},
            timeout=timeout,
        )
        r.raise_for_status()
        f = parse_detail(r.text)
    except (httpx.HTTPError, ValueError):
        return ""
    if f.get("구분") and f.get("구분") != CATEGORY:
        return ""
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})", f.get("신고필증발급일자", ""))
    return m.group(0) if m else ""
