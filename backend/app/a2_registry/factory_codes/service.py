"""해외제조업소 코드 갱신 관리. 담당: KHS(12/04까지 YHS) [신규] A2-5

제안서 2번, HS 결정 11/25로 범위에 다시 넣음(RULES 11-8-1).
- 만료일 = 등록(갱신)일 + FACTORY_CODE_VALID_YEARS(기본 2년).
  근거: 수입식품안전관리 특별법 시행규칙(해외제조업소 등록 유효기간) — 최신본 확인 필요.
- 등록일을 모르면 만료일을 추측하지 않고 "확인 필요"로 둔다.
- 코드 목록은 등록된 실적·제품(수입신고서·성적서)의 제조업소 코드와 samples/mfds/factories.json(가상)에서 모은다.
  이미 저장된 등록일(담당자 입력)은 덮어쓰지 않는다.

공개 함수(다른 영역·alerts는 이것만): expires_on, status_for, list_factories, update_registered_on
"""

import re
from datetime import date

from app.a2_registry.factory_codes.models import FactoryCode, FactoryStatus
from app.a2_registry.records.service import to_date
from app.core.config import REPO_ROOT, get_settings
from app.core.errors import AppError
from app.core.storage import work_db_more as store

SAMPLE_FILE = REPO_ROOT / "samples" / "mfds" / "factories.json"
SAMPLE_SOURCE = "samples(가상)"  # 가상 샘플 출처 — 탭 2 목록·알림에서 숨김(12/04)


def expires_on(registered_on: date, years: int | None = None) -> date:
    """등록(갱신)일 + 설정 년수. 2월 29일은 28일로."""
    y = years if years is not None else get_settings().factory_code_valid_years
    try:
        return registered_on.replace(year=registered_on.year + y)
    except ValueError:
        return registered_on.replace(year=registered_on.year + y, day=28)


def status_for(
    registered_on: date | None, today: date, stages: list[int], years: int | None = None
) -> tuple[FactoryStatus, date | None, int | None]:
    """(상태, 만료일, 남은 날). 순수 함수. 만료일 당일까지는 유효."""
    if registered_on is None:
        return "확인 필요", None, None
    exp = expires_on(registered_on, years)
    days = (exp - today).days
    if days < 0:
        return "만료", exp, days
    if stages and days <= max(stages):
        return "만료 임박", exp, days
    return "유효", exp, days


def _discovered() -> dict[str, dict]:
    """등록 데이터·가상 샘플에서 코드 모으기. code → {name, address, source}"""
    found: dict[str, dict] = {}

    def add(code: str, name: str, address: str, source: str) -> None:
        code = (code or "").strip().upper()
        if not code:
            return
        cur = found.setdefault(code, {"name": "", "address": "", "source": source})
        cur["name"] = cur["name"] or (name or "")
        cur["address"] = cur["address"] or (address or "")

    for rec, _ in store.list_records():
        add(rec.factory_code, rec.factory_name, rec.factory_address, "실적")
    for p in store.list_products():
        add(
            p.get("maker_code", ""),
            p.get("maker_name", ""),
            p.get("maker_address", ""),
            "제품 등록",
        )
    # 선적서류 폴더 수입신고서에서 읽은 업소 등록번호(12/04, OCR 값일 수 있어 상태는 sync에서 '확인 필요')
    from app.a2_registry.drive_import.shipping_decl import decl_factories

    for code, f in decl_factories().items():
        add(code, f.get("name", ""), f.get("address", ""), "선적서류 수입신고서")
    # 가상 샘플(samples/mfds/factories.json)은 탭 2 목록에 넣지 않는다(LSY 12/04: 실제 자료만).
    # 파일은 지우지 않음(a3 공장 후보 mock·테스트가 씀). 예전에 들어간 가상 줄은 list_factories에서 숨긴다.
    return found


def sync() -> None:
    """새로 보인 코드를 표에 넣는다. 저장된 등록일·이름은 그대로 둔다."""
    for code, info in _discovered().items():
        if store.get_factory(code):
            continue
        store.save_factory(
            {"code": code, **info, "registered_on": None, "expires_on": None, "status": "확인 필요"}
        )


MFDS_SOURCE = "식약처 조회(수입식품정보마루)"
MANUAL_EXPIRES = "담당자 만료일"  # 담당자가 만료일을 직접 넣거나 업소명 검색 결과에서 고름(12/04)
CODE_RE = re.compile(r"^[A-Z]{2}\d{9}$")  # 해외제조업소 등록번호: 영문 2 + 숫자 9


def code_variants(code: str) -> list[str]:
    """형식이 틀린 코드 → 숫자 9자리로 맞춘 후보(12/04 LSY: 0이 여러 개 붙은 곳에서 0 개수를 잘못 읽음, 보통 중간).
    0이 이어진 묶음(예: '1000045'의 '0000')의 길이만 하나씩 늘리거나 줄인다(2자리 차이까지). 맞는 형식이면 []."""
    c = re.sub(r"[\s\-]", "", (code or "").strip().upper())
    if CODE_RE.match(c):
        return []
    m = re.match(r"^([A-Z]{2})(\d{7,11})$", c)
    if not m:
        return []
    head, digits = m.groups()
    cur = {digits}
    for _ in range(abs(len(digits) - 9)):
        nxt: set[str] = set()
        for d in cur:
            for z in re.finditer(r"0+", d):
                i, j = z.span()
                nxt.add(d[:i] + d[i : j - 1] + d[j:] if len(d) > 9 else d[:i] + "0" + d[i:])
        cur = nxt
    return sorted(head + d for d in cur if len(d) == 9)


def _to_model(row: dict, today: date, stages: list[int]) -> FactoryCode:
    reg = to_date(row.get("registered_on"))
    status, exp, days = status_for(reg, today, stages)
    official = (
        to_date(row.get("expires_on"))
        if row.get("source") in (MFDS_SOURCE, MANUAL_EXPIRES)
        else None
    )
    if official:
        # 사이트 만료일은 갱신이 반영된 값 → 계산값(처음 등록일 + 2년) 대신 그대로 쓴다(LSY 12/04)
        exp, days = official, (official - today).days
        status = "만료" if days < 0 else ("만료 임박" if stages and days <= max(stages) else "유효")
    return FactoryCode(
        code=row["code"],
        name=row.get("name") or "",
        address=row.get("address") or "",
        registered_on=reg.isoformat() if reg else None,
        expires_on=exp.isoformat() if exp else None,
        days_left=days,
        status=status,
        source=row.get("source") or "",
    )


def codes_for(shipper_id: str) -> set[str]:
    """이 화주의 실적·수입신고서·선적서류 수입신고서에 나온 업소 코드(12/04: 사이드바 화주로 거르기)."""
    out = {rec.factory_code for rec, _ in store.list_records(shipper_id)}
    out |= {str(p.get("maker_code") or "") for p in store.list_products(shipper_id)}
    from app.a2_registry.drive_import.shipping_decl import decl_factories

    out |= {c for c, f in decl_factories().items() if f.get("shipper") in (shipper_id, None, "")}
    return {c.strip().upper() for c in out if c}


def list_factories(
    within_days: int | None = None, today: date | None = None, shipper_id: str | None = None
) -> list[FactoryCode]:
    """전체 목록. within_days를 주면 그 안에 만료되는 코드만(이미 만료·확인 필요 제외).
    shipper_id를 주면 그 화주 자료에 나온 코드만."""
    sync()
    mine = codes_for(shipper_id) if shipper_id else None
    today = today or date.today()
    stages = get_settings().alert_days
    out = [
        _to_model(r, today, stages)
        for r in store.list_factories()
        if r.get("source") != SAMPLE_SOURCE and (mine is None or r["code"].upper() in mine)
    ]
    if within_days is not None:
        out = [f for f in out if f.days_left is not None and 0 <= f.days_left <= within_days]
    order = {"만료": 0, "만료 임박": 1, "확인 필요": 2, "유효": 3}
    return sorted(
        out, key=lambda f: (order[f.status], f.days_left if f.days_left is not None else 0, f.code)
    )


def update_registered_on(
    code: str, registered_on: str | None, today: date | None = None
) -> FactoryCode:
    row = store.get_factory(code.upper())
    if not row:
        raise AppError("not_found", f"해외제조업소 코드 {code}이(가) 없습니다.", 404)
    reg = to_date(registered_on) if registered_on else None
    if registered_on and not reg:
        raise AppError("invalid_input", "등록일은 YYYY-MM-DD 형식으로 넣어 주세요.")
    today = today or date.today()
    model = _to_model(
        {**row, "registered_on": reg.isoformat() if reg else None}, today, get_settings().alert_days
    )
    store.save_factory(
        {
            **row,
            "registered_on": model.registered_on,
            "expires_on": model.expires_on,
            "status": model.status,
            "source": row.get("source") or "담당자",
        }
    )
    return model


def refresh_from_mfds(lookup=None, today: date | None = None, search=None) -> dict:
    """수입식품정보마루에서 등록(승인)일·만료일을 가져온다(google-test 전용, LSY 12/04).
    담당자가 직접 넣은 등록일(source '담당자')은 덮지 않는다. 만료일은 사이트 값(갱신 반영)을 그대로 쓴다."""
    from app.a2_registry.factory_codes import mfds_bssh

    lookup = lookup or mfds_bssh.lookup
    search = search or (mfds_bssh.search_by_name if lookup is mfds_bssh.lookup else (lambda _n: []))
    sync()
    today = today or date.today()
    filled, failed = [], []
    suggested: list[dict] = []
    by_name: list[dict] = []
    for row in store.list_factories():
        if row.get("source") == SAMPLE_SOURCE:
            continue  # 가상 샘플은 사이트에 조회하지 않음(12/04)
        if row.get("source") == MANUAL_EXPIRES or (
            row.get("registered_on") and row.get("source") == "담당자"
        ):
            continue
        got = lookup(row["code"])
        fixed = ""
        if not got.get("expires_on"):
            # 0 묶음 길이를 잘못 읽은 코드 → 0 개수만 고쳐 다시 찾기, 딱 하나만 찾히면 그 만료일(12/04)
            variants = code_variants(row["code"])
            # 고친 코드가 이미 목록에 있으면(같은 업소가 두 번 들어간 것) 그 만료일을 먼저 쓴다
            mine = [(v, f) for v in variants if (f := store.get_factory(v)) and f.get("expires_on")]
            hits = (
                [(v, {"expires_on": f["expires_on"], "name": f.get("name", "")}) for v, f in mine]
                if mine
                else [(v, g) for v in variants if (g := lookup(v)).get("expires_on")]
            )
            if len(hits) == 1:
                fixed, got = hits[0]
        if not got.get("expires_on") and row.get("name"):
            # 코드를 잘못 가져온 경우(12/04): 업소명으로 찾아 하나로 좁혀지면 그 만료일(확인 필요)
            pick = None
            for q in name_queries(row["name"]):
                pick = _pick_by_name(row, search(q))
                if pick:
                    break
            if pick:
                fixed, got = pick["code"], pick
                by_name.append({"code": row["code"], "site_code": pick["code"]})
        if not got.get("registered_on") and not got.get("expires_on"):
            failed.append(row["code"])
            continue
        if fixed and not any(b["code"] == row["code"] for b in by_name):
            suggested.append({"code": row["code"], "site_code": fixed})
        new = {
            **row,
            "name": row.get("name") or got.get("name", ""),
            "registered_on": got.get("registered_on") or row.get("registered_on"),
            "expires_on": got.get("expires_on") or None,
            "source": MFDS_SOURCE if got.get("expires_on") else row.get("source"),
        }
        m = _to_model(new, today, get_settings().alert_days)
        new["expires_on"], new["status"] = m.expires_on, m.status
        store.save_factory(new)
        filled.append(row["code"])
    return {"filled": filled, "failed": failed, "fixed": suggested, "by_name": by_name}


CORP_WORDS = r"\b(CO|COMPANY|LTD|LIMITED|INC|CORP|CORPORATION|LLC|GMBH|SDN|BHD|PTE|PVT|PLC|S\.?A|SRL|SPA|AG|JSC)\b\.?"


def name_queries(name: str) -> list[str]:
    """업소명 검색어(12/04: 사이트는 표기가 조금만 달라도 못 찾음): 그대로 → 회사 형태 글자 뺀 이름 → 앞 두 낱말 → 첫 낱말."""
    raw = " ".join((name or "").split())
    core = " ".join(re.sub(CORP_WORDS, " ", re.sub(r"[,.()]", " ", raw.upper())).split())
    words = core.split()
    out = [raw, core, " ".join(words[:2]), words[0] if words and len(words[0]) >= 4 else ""]
    return [q for q in dict.fromkeys(out) if len(q) >= 2]


def _addr_key(t: str) -> str:
    return re.sub(r"[^0-9A-Z가-힣]", "", (t or "").upper())


def _pick_by_name(row: dict, items: list[dict]) -> dict | None:
    """업소명 검색 결과 중 만료일 있는 것이 하나뿐이면 그것. 여럿이면 주소가 같은(한쪽이 다른 쪽을 포함) 것 하나만.
    못 좁히면 None(담당자가 화면에서 고름)."""
    items = [i for i in items if i.get("expires_on")]
    if len(items) == 1:
        return items[0]
    mine = _addr_key(row.get("address", ""))
    if len(mine) < 8:
        return None
    same = [i for i in items if (k := _addr_key(i.get("address", ""))) and (k in mine or mine in k)]
    return same[0] if len(same) == 1 else None


def set_expires(
    code: str, expires_on: str | None, name: str = "", today: date | None = None
) -> FactoryCode:
    """담당자가 만료일을 직접 넣거나 업소명 검색 결과에서 고른다(12/04). 비우면 '확인 필요'로 되돌림."""
    row = store.get_factory(code.upper())
    if not row:
        raise AppError("not_found", f"해외제조업소 코드 {code}이(가) 없습니다.", 404)
    exp = to_date(expires_on) if expires_on else None
    new = {
        **row,
        "name": row.get("name") or name,
        "expires_on": exp.isoformat() if exp else None,
        "source": MANUAL_EXPIRES if exp else "담당자",
    }
    model = _to_model(new, today or date.today(), get_settings().alert_days)
    new["status"] = model.status
    store.save_factory(new)
    return model


def search_site(name: str) -> list[dict]:
    """업소명으로 수입식품정보마루 찾기(만료일 포함)."""
    from app.a2_registry.factory_codes import mfds_bssh

    return mfds_bssh.search_by_name(name)


def missing_codes(shipper_id: str) -> list[dict]:
    """검역이력에 제조사 이름은 있는데 업소코드가 없는 업소(12/04 LSY: 탭 2 하단 토글).
    이 업소의 수입신고서·성적서를 탭 2에 올리면 기능 3이 이름으로 코드를 찾는다. 이름별 행 수·모델."""
    from app.a3_judge.history_lookup.model_key import split_maker
    from app.core.schema.history import C_MAKER
    from app.core.storage.work_db import list_rows

    out: dict[str, dict] = {}
    for row in list_rows(shipper_id):
        name, code = split_maker(row.text(C_MAKER))
        name = (name or "").strip()
        if not name or code:
            continue
        item = out.setdefault(name, {"name": name, "rows": 0, "models": []})
        item["rows"] += 1
        if row.model and row.model not in item["models"]:
            item["models"].append(row.model)
    return sorted(out.values(), key=lambda x: -x["rows"])
