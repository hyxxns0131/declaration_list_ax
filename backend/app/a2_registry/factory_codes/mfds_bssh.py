"""수입식품정보마루 해외제조업소 조회 → 등록(승인)일·만료일. google-test 브랜치 전용(PR 안 함, LSY 12/04).

LSY의 lookup_bssh.py(fetch_establishments)와 같은 주소·같은 읽는 법. 공식 공개 API가 아니라 사이트 내부 주소라
모양이 바뀌면 빈 값이 온다 → 부르는 쪽은 "확인 필요"로 둔다. 실패해도 예외를 밖으로 내지 않는다.
"""

import re
from html.parser import HTMLParser

import httpx

LIST_URL = "https://impfood.mfds.go.kr/CFCCC01F02/getList2"
REFERER = "https://impfood.mfds.go.kr/CFCCC01F02"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)


class _BsshParser(HTMLParser):
    """<tbody class="tb_left"> 안 <td><strong class="td-title">라벨</strong>값</td>. '번호'가 나오면 새 업소."""

    def __init__(self) -> None:
        super().__init__()
        self._depth = 0
        self._in_td = self._in_title = False
        self._label: list[str] = []
        self._value: list[str] = []
        self._cur: dict[str, str] = {}
        self.records: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        cls = (dict(attrs).get("class") or "").split()
        if tag == "tbody":
            if self._depth or "tb_left" in cls:
                self._depth += 1
            return
        if not self._depth:
            return
        if tag == "td":
            self._in_td, self._label, self._value = True, [], []
        elif tag == "strong" and self._in_td and "td-title" in cls:
            self._in_title = True

    def handle_endtag(self, tag: str) -> None:
        if not self._depth:
            return
        if tag == "tbody":
            self._depth -= 1
            if not self._depth:
                self._flush()
        elif tag == "strong":
            self._in_title = False
        elif tag == "td" and self._in_td:
            self._in_td = False
            label = " ".join("".join(self._label).split())
            if label:
                if label == "번호" and self._cur:
                    self._flush()
                self._cur[label] = " ".join("".join(self._value).split())

    def handle_data(self, data: str) -> None:
        if self._in_td:
            (self._label if self._in_title else self._value).append(data)

    def _flush(self) -> None:
        if "업소코드" in self._cur:
            self.records.append(self._cur)
        self._cur = {}


def _date(s: str) -> str:
    m = re.search(r"(\d{4})[-./](\d{1,2})[-./](\d{1,2})", s or "")
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else ""


def parse_list(html: str, code: str) -> dict[str, str]:
    """{name, country, registered_on, expires_on} 또는 {}. 코드가 정확히 같은 업소만."""
    p = _BsshParser()
    p.feed(html)
    for r in p.records:
        if r.get("업소코드", "").strip().upper() == code.strip().upper():
            return {
                "name": r.get("업소명", ""),
                "country": r.get("국가", ""),
                "registered_on": _date(r.get("등록(승인)일", "")),
                "expires_on": _date(r.get("만료일", "")),
            }
    return {}


def lookup(code: str, timeout: float = 15) -> dict[str, str]:
    params = {
        "page": "1", "limit": "10", "active2": "active", "totalCnt2": "",
        "srchBsshCode": code.strip(), "srchEstCd": "", "srchBsshTy": "ovsmnfst",
        "srchBsshSttus": "ALL", "srchNtnCd": "", "srchBsshNm": "", "srchBsshAddr": "",
        "srchFoodSeCd": "",
    }  # fmt: skip
    try:
        r = httpx.get(
            LIST_URL,
            params=params,
            headers={"User-Agent": USER_AGENT, "Referer": REFERER},
            timeout=timeout,
        )
        r.raise_for_status()
        return parse_list(r.text, code)
    except Exception:  # noqa: BLE001 — 사이트 문제는 '확인 필요'로 둔다
        return {}
