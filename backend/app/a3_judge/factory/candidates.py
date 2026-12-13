"""회사명 → 등록 공장 목록(식약처 API, core/mfds.py). 담당: LSY [재사용] A3-3

이름이 회사 형태 글자만 다르면(name_match) 등록 이름이 될 법한 형태로 다시 찾는다(12/03).

식약처에서 못 찾았고 samples/mfds/*.json(가상 공장)에 같은 회사명이 있으면 그것을 쓴다(시연용).
파일이 여러 개면 모두 읽는다(factories.json 기본 + 시연용 추가 파일, 예: demo_lsy.json).
조회 실패(키 없음·통신 오류)는 None → 호출한 쪽이 "해외제조업소 조회 실패 → 수기 확인".
"""

import json
import os
import re

from app.a3_judge.factory.name_match import core_name, name_variants, same_company
from app.core.config import REPO_ROOT
from app.core.mfds import MfdsError, factories

MOCK_DIR = REPO_ROOT / "samples" / "mfds"


def _mock(company: str) -> list[dict]:
    data: list[dict] = []
    for p in sorted(MOCK_DIR.glob("*.json")):
        data += json.loads(p.read_text(encoding="utf-8"))
    return [f for f in data if same_company(f.get("name", ""), company)]


def _registered(company: str) -> list[dict]:
    """탭 2(서류 등록)에 등록된 해외제조업소 중 같은 회사(12/04: 식약처 API 키가 없어도 등록 자료로 찾기).
    탭 2 목록은 실적·수입신고서에서 온 코드라 식약처 등록 상태(취소·취하)는 모른다 → '정상'으로 두고 출처 'registry'."""
    try:
        from app.a2_registry.factory_codes.service import list_factories

        facs = list_factories()
    except Exception:  # noqa: BLE001 — 등록 자료를 못 읽어도 판단은 계속(수기 확인)
        return []
    return [
        {"code": f.code, "name": f.name, "address": f.address, "status": "정상"}
        for f in facs
        if f.code and same_company(f.name, company)
    ]


SITE_MAX_TRIES = 6  # 사이트에 너무 많이 묻지 않게(회사별 1번만 기억)


def _toggle_dot(name: str) -> str:
    n = name.rstrip()
    return n[:-1] if n.endswith(".") else f"{n}."


def _site_names(company: str) -> list[str]:
    """크롤링으로 넣어 볼 이름(12/04 LSY 실제 검색 경험 순서): ① 서류 그대로 → ② 띄어쓰기만 바꾼 것
    (', ' ↔ ',') → ③ 끝 점 있음·없음 → ④ 회사 형태 뺀 이름. 최대 SITE_MAX_TRIES개."""
    base = " ".join((company or "").split())
    if not base:
        return []
    spaced = [
        re.sub(r",\s*", ", ", base),
        re.sub(r",\s+", ",", base),
        re.sub(r"\.\s+(?=[A-Za-z])", ".", base),
    ]
    names = [base, *spaced]
    names += [_toggle_dot(n) for n in list(names)]
    core = core_name(company)
    if core:
        names.append(core)
    out: list[str] = []
    for n in names:
        if n and n not in out:
            out.append(n)
    return out[:SITE_MAX_TRIES]


_SITE_CACHE: dict[str, list[dict]] = {}


def _site(company: str) -> list[dict]:
    """수입식품정보마루 업소명 찾기(크롤링, 탭 2 '업소명으로 찾기'와 같은 것, 12/04 LSY: API 키 없어도).
    회사 형태만 다른 이름도 한 번 더. 같은 회사만 남긴다. 회사명별로 한 번만 묻는다(행마다 다시 안 감)."""
    if os.environ.get("PYTEST_CURRENT_TEST"):
        return []  # 테스트에서 실제 사이트에 가지 않음
    key = company.strip().upper()
    if key in _SITE_CACHE:
        return _SITE_CACHE[key]
    from app.a2_registry.factory_codes.service import search_site

    found: list[dict] = []
    for v in _site_names(company):
        found = [
            f for f in search_site(v) if f.get("code") and same_company(f.get("name", ""), company)
        ]
        if found:
            break
    # 같은 업소가 사이트 화면에서 두 번 잡히는 일이 있어 코드로 한 번만(12/04 LSY: 사이트엔 1개인데 2개로 셈)
    out: list[dict] = []
    for f in found:
        if any(o["code"] == f["code"] for o in out):
            continue
        out.append(
            {
                "code": f["code"],
                "name": f.get("name", ""),
                "address": f.get("address", ""),
                "status": "정상",
            }
        )
    _SITE_CACHE[key] = out
    return out


def lookup(company: str) -> tuple[list[dict] | None, str]:
    """(공장 목록 또는 None, 출처 'mfds'·'registry'·'site'·'mock'·'error'). 식약처에서 못 찾거나 키가 없으면 탭 2 등록 자료."""
    if not company:
        return [], "mfds"
    try:
        got = factories(company)
    except MfdsError:
        got = None
    if got:
        return got, "mfds"
    # 회사 형태 글자만 다른 등록 이름으로 다시 찾기(12/03: 'CO., LTD.' ↔ 'COMPANY LIMITED' 등)
    if got is not None:
        for v in name_variants(company):
            try:
                again = factories(v)
            except MfdsError:
                break
            again = [f for f in again if same_company(f.get("name", ""), company)]
            if again:
                return again, "mfds"
    reg = _registered(company)
    if reg:
        return reg, "registry"
    site = _site(company)
    if site:
        return site, "site"
    mock = _mock(company)
    if mock:
        return mock, "mock"
    return (got, "mfds") if got is not None else (None, "error")
