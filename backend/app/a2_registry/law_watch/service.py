"""공전 개정 알림 (C-3 기준 개정 감시의 첫 단계, HS 요청 12/08). 담당: KHS

법제처 OPEN API(행정규칙)에서 '기구 및 용기·포장의 기준 및 규격'(식약처 고시) 발령 목록을 받아
새 개정이 보이면 '확인 안 함'으로 쌓는다. 담당자가 실적 관리 화면에서 [확인]을 체크하면 목록에서 빠지고 기록은 남는다.
기존 도구 실적 시트의 '알림 · 확인 안 한 n건' 표와 같은 쓰임. 링크는 국가법령정보센터 행정규칙 본문(OC 값은 링크에 넣지 않음).
법제처 API는 등록한 공인 IP에서만 응답한다 → 실패하면 이유만 돌려주고 쌓인 기록은 그대로 보인다.
저장: DATA_DIR/law_watch.json (PC 안, 커밋 안 함)
"""

import json
from datetime import datetime, timedelta

import httpx

from app.core.config import get_settings

LAW_NAME = "기구 및 용기·포장의 기준 및 규격"  # 식약처 고시 이름(옛 이름 '…기준·규격'도 같은 고시)
SEARCH_URL = "https://www.law.go.kr/DRF/lawSearch.do"
VIEW_URL = "https://www.law.go.kr/admRulInfoP.do?admRulSeq={seq}"
CHECK_EVERY = timedelta(hours=6)  # 화면을 열 때마다 법제처를 부르지 않게
KEEP = 10  # 화면 '지난 개정'에 보일 수


def _path():
    return get_settings().data_path / "law_watch.json"


def _load() -> dict:
    p = _path()
    if p.exists():
        try:
            return json.loads(p.read_text(encoding="utf-8"))
        except ValueError:
            pass
    return {"items": [], "checked_at": "", "error": ""}


def _store(data: dict) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _norm(name: str) -> str:
    return "".join(ch for ch in name if ch not in " ·")


# 지금 이름 + 옛 이름('기구 및 용기·포장의 기준·규격', 2009년 고시)
NAMES = {_norm(LAW_NAME), _norm("기구 및 용기·포장의 기준·규격")}


def _day(v: str) -> str:
    v = (v or "").strip()
    return f"{v[:4]}-{v[4:6]}-{v[6:8]}" if len(v) == 8 and v.isdigit() else v


def parse(body: dict) -> list[dict]:
    """법제처 응답 → [{seq, name, no, kind, issued, effective, url}] (이 고시만, 발령일 최신 순)."""
    rows = (body.get("AdmRulSearch") or {}).get("admrul") or []
    rows = rows if isinstance(rows, list) else [rows]
    out = []
    for r in rows:
        name = (r.get("행정규칙명") or "").strip()
        if _norm(name) not in NAMES:
            continue
        seq = str(r.get("행정규칙일련번호") or "").strip()
        if not seq:
            continue
        out.append(
            {
                "seq": seq,
                "name": name,
                "no": (r.get("발령번호") or "").strip(),
                "kind": (r.get("제개정구분명") or "").strip(),
                "issued": _day(r.get("발령일자") or ""),
                "effective": _day(r.get("시행일자") or ""),
                "url": VIEW_URL.format(seq=seq),
            }
        )
    return sorted(out, key=lambda x: (x["issued"], x["seq"]), reverse=True)


def _fetch() -> list[dict]:
    oc = get_settings().law_api_oc
    if not oc:
        raise RuntimeError("LAW_API_OC 없음")
    got: list[dict] = []
    for nw in (1, 2):  # 1 현행 · 2 연혁
        r = httpx.get(
            SEARCH_URL,
            params={
                "OC": oc,
                "target": "admrul",
                "type": "JSON",
                "query": LAW_NAME,
                "display": 100,
                "nw": nw,
            },
            timeout=20,
        )
        r.raise_for_status()
        try:
            body = r.json()
        except ValueError as e:
            raise RuntimeError(
                "법제처 응답 형식 오류 — 이 PC의 공인 IP가 법제처에 등록됐는지 확인"
            ) from e
        if "AdmRulSearch" not in body:
            raise RuntimeError("법제처 인증 실패 — OC 값 또는 등록 IP 확인")
        got += parse(body)
    seen: dict[str, dict] = {}
    for x in got:
        seen.setdefault(x["seq"], x)
    return sorted(seen.values(), key=lambda x: (x["issued"], x["seq"]), reverse=True)


def merge(data: dict, fetched: list[dict], now: str) -> int:
    """새 개정만 '확인 안 함'으로 추가. 처음 불러올 때는 가장 최근 1건만 알림, 나머지는 지난 기록(확인함). 반환: 새 알림 수."""
    have = {x["seq"] for x in data["items"]}
    first = not data["items"]
    new = 0
    for i, x in enumerate(fetched):
        if x["seq"] in have:
            continue
        old = first and i > 0
        data["items"].append(
            {**x, "found_at": now, "confirmed_at": now if old else "", "baseline": old}
        )
        new += 0 if old else 1
    data["items"].sort(key=lambda x: (x["issued"], x["seq"]), reverse=True)
    return new


def view(data: dict) -> dict:
    items = data["items"]
    return {
        "law": LAW_NAME,
        "unconfirmed": [x for x in items if not x.get("confirmed_at")],
        "recent": items[:KEEP],
        "checked_at": data.get("checked_at", ""),
        "error": data.get("error", ""),
    }


def status(refresh: bool = False) -> dict:
    data = _load()
    last = data.get("checked_at") or ""
    due = refresh or not last or datetime.now() - datetime.fromisoformat(last) > CHECK_EVERY
    if due:
        now = datetime.now().isoformat(timespec="seconds")
        try:
            merge(data, _fetch(), now)
            data["error"] = ""
        except (httpx.HTTPError, RuntimeError) as e:
            data["error"] = str(e) if isinstance(e, RuntimeError) else "법제처 연결 실패"
        data["checked_at"] = now
        _store(data)
    return view(data)


def confirm(seq: str, on: bool = True) -> dict:
    data = _load()
    hit = False
    for x in data["items"]:
        if x["seq"] == seq:
            x["confirmed_at"] = datetime.now().isoformat(timespec="seconds") if on else ""
            hit = True
    if hit:
        _store(data)
    return view(data)


def summary_for(seq: str) -> dict:
    """알림 줄 [?] 요약(summary.py). 모르는 번호면 빈 요약."""
    from app.a2_registry.law_watch import summary

    rev = next((x for x in _load()["items"] if x["seq"] == seq), None)
    if rev is None:
        return {
            "related": False,
            "head": "",
            "target": "",
            "ours": "",
            "items": [],
            "main": "",
            "source": "",
        }
    return summary.summary(rev)
