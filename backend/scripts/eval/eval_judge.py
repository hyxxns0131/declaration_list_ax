"""판단 칸 일치율: 기존 검역이력 시트(정답) ↔ 우리 검역 리스트(work_db). 담당: LSY (a3_judge 판단 칸)
AI는 쓰지 않는다. 화면에는 개수·비율만 찍고, 값·모델·화주명은 찍지 않는다. 상세는 data/eval/eval_judge.json(git 제외).

비교 칸: 재질 · 실적접수번호(접수번호 12자리만) · 제조사(업소코드, 없으면 이름) · 재질 구분 + 신고건 묶음(행 짝 일치율)
정답 시트 머리글 차이는 이름으로 맞춘다: 앞뒤 띄어쓰기 제거(' 카톤 수' → '카톤 수'), 'FALSE'(체크박스)·'빈컬럼'은 무시.
신고건 경계 = 시트의 빈 행. 엑셀이면 빈 행 그대로, Supabase(빈 행 빼고 적재)면 row_no가 건너뛴 곳.

정답 시트 고르기 (둘 중 하나)
- 기본: Supabase samc_sheet_rows의 화주 탭(로그인 = .env 관리자 계정, 읽기만). 따로 넣을 파일 없음.
- --xlsx <경로>: PC에 있는 검역이력 엑셀. data/eval/ 처럼 git에 안 올라가는 곳에 둔다.

실행: cd backend && .venv/Scripts/python scripts/eval/eval_judge.py [--xlsx data/eval/검역이력.xlsx] [--tabs A기업=A,B기업=B]
"""

import argparse
import json
import re
import sys
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from pydantic import BaseModel  # noqa: E402

from app.a2_registry.records import service as records  # noqa: E402
from app.a3_judge.record_pick import rank  # noqa: E402
from app.core import llm  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.schema.history import (  # noqa: E402
    C_BL,
    C_CARGO,
    C_MAKER,
    C_MATERIAL,
    C_NAME_EN,
    C_NAME_KO,
    C_RECORD,
    C_SPEC,
    C_VESSEL,
    COLUMNS,
)
from app.core.storage import work_db  # noqa: E402

C_DECL_DATE = "검역 신고일자"  # 26칸 24번 (core/schema/history.py 열 목록과 같은 이름)
IGNORED_HEADERS = {"FALSE", "TRUE", "체크", "빈컬럼"}  # 체크박스 칸·빈 칸 (실제 시트 머리글)
RECORD_DIGITS = 12  # 실적접수번호 자리 수 (값 형식 '202300233982 (2023.04.25)', AGENTS 5-5)


# ---------- 값 정리 ----------
def _clean(v: object) -> str:
    return re.sub(r"\s+", "", str(v or "")).upper()


def norm_material(v: object) -> str:
    parts = [p for p in re.split(r"[,，/·\n]+", str(v or "")) if p.strip()]
    return ",".join(sorted(_clean(p) for p in parts))


def norm_record(v: object) -> str:
    m = re.search(rf"\d{{{RECORD_DIGITS}}}", str(v or ""))
    return m.group(0) if m else _clean(v)


def norm_maker(v: object) -> str:
    m = re.search(r"\(([^()]+)\)\s*$", str(v or ""))
    return _clean(m.group(1)) if m else _clean(v)


COMPARE = {  # 칸 → 정리 함수
    C_MATERIAL: norm_material,
    C_RECORD: norm_record,
    C_MAKER: norm_maker,
    C_SPEC: _clean,
}


def shape(v: object) -> str:
    """값의 형식만(글자 A·한글 가·숫자 9, 나머지 그대로). 화면에 값 대신 찍는다."""
    t = str(v or "").strip()
    t = re.sub(r"[A-Za-z]", "A", t)
    t = re.sub(r"[가-힣]", "가", t)
    return re.sub(r"\d", "9", t)[:40] or "(빈 값)"


def norm_any(v: object) -> str:
    """날짜는 YYYY-MM-DD, 숫자는 소수 둘째 자리까지, 나머지는 띄어쓰기·대소문자 무시."""
    t = str(v or "").strip()
    d = records.to_date(t) if re.match(r"^\d{4}[.\-/]\d{1,2}[.\-/]\d{1,2}", t) else None
    if d:
        return d.isoformat()
    try:
        return f"{round(float(t.replace(',', '')), 2):g}"
    except ValueError:
        return _clean(t)


# 비교하지 않는 칸: 짝 맞추기 키(B/L), 환율·환율로 계산하는 칸, 신고 뒤 사람이 적는 칸
SKIP_COLUMNS = {
    C_BL,
    "가격(USD)",
    "USD 환율",
    "CI 통화 환율",
    "검역 신고일자",
    "승인번호",
    "비고",
}


def norm_vessel(v: object) -> str:
    """모선명: 정답 시트는 '배 이름 / 항차'(예 '… / 9999A'), 우리는 배 이름만 → '/' 앞만 비교."""
    return _clean(str(v or "").split("/")[0])


EXTRA = {c: norm_any for c in COLUMNS if c not in COMPARE and c not in SKIP_COLUMNS}
EXTRA[C_VESSEL] = norm_vessel
# 화물관리번호: 정답 시트는 하이픈(MRN-MSN-HSN)으로 나눠 적고 우리는 붙여 적는다 → 하이픈 빼고 비교
EXTRA[C_CARGO] = lambda v: _clean(str(v or "").replace("-", ""))


def norm_product_name(v: object) -> str:
    """제품명(한글·영문): 같은 모델 + 같은 본품/부분품 구분이면 같은 제품명으로 본다(12/14 담당자 결정).
    품명 표기(공식 품명 vs 줄인 품명), 영문 어순('SPARE PARTS FOR X' vs 'X SPARE PARTS'),
    뒤에 붙은 메모는 비교하지 않는다. 괄호 속 모델이 없으면 글자 그대로 비교."""
    t = str(v or "")
    m = re.search(r"\(([^()]+)\)", t)
    if not m:
        return _clean(t)
    part = bool(re.search(r"부분품|SPARE\s*PARTS?", t, re.IGNORECASE))
    return f"{_clean(m.group(1))}|{'부분품' if part else '본품'}"


EXTRA[C_NAME_KO] = norm_product_name
EXTRA[C_NAME_EN] = norm_product_name


# ---------- 정답 시트 읽기 ----------
def _header_map(cells: dict) -> dict:
    out = {}
    for k, v in cells.items():
        key = str(k).strip()
        if key and key not in IGNORED_HEADERS:
            out[key] = v
    return out


def _with_groups(rows: list[tuple[int, dict]]) -> list[dict]:
    """(행 번호, 칸) → 칸 + _group. 행 번호가 건너뛰면 새 신고건."""
    out, group, prev = [], 0, None
    for row_no, cells in sorted(rows, key=lambda x: x[0]):
        if prev is not None and row_no != prev + 1:
            group += 1
        prev = row_no
        out.append({**_header_map(cells), "_group": group})
    return out


def gold_from_xlsx(path: Path, tabs: dict[str, str]) -> dict[str, list[dict]]:
    import openpyxl

    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out: dict[str, list[dict]] = {}
    names = wb.sheetnames
    # 탭 이름은 실제 화주명일 수 있어 찍지 않는다. 번호(#1부터)와 머리글 유무만 알려 준다.
    has_bl = []
    for n, name in enumerate(names, start=1):
        rows30 = wb[name].iter_rows(max_row=30, values_only=True)
        if any(C_BL in [str(c or "").strip() for c in r] for r in rows30):
            has_bl.append(n)
    print(f"엑셀 탭 {len(names)}개 · 'B/L Number' 머리글이 있는 탭 번호: {has_bl or '없음'}")
    for tab, sid in tabs.items():
        if tab.startswith("#") and tab[1:].isdigit() and 0 < int(tab[1:]) <= len(names):
            tab = names[int(tab[1:]) - 1]
        elif tab not in names:
            print(
                f'  화주 {sid}: 그 이름의 탭이 없음 → --tabs "#번호={sid}"로 번호를 지정해 보세요'
            )
            continue
        header: list[str] | None = None
        rows = []
        for i, vals in enumerate(wb[tab].iter_rows(values_only=True), start=1):
            vals = ["" if c is None else str(c) for c in vals]
            if header is None:
                if C_BL in [v.strip() for v in vals]:
                    header = vals
                continue
            if not any(v.strip() for v in vals):
                continue  # 빈 행 = 신고건 경계 (행 번호가 건너뛰는 것으로 남는다)
            rows.append((i, dict(zip(header, vals, strict=False))))
        if header is None:
            print(f"  화주 {sid}: 그 탭에서 'B/L Number' 머리글을 못 찾음")
        out[sid] = _with_groups(rows)
    return out


def gold_from_supabase(tabs: dict[str, str]) -> dict[str, list[dict]] | None:
    import importlib.util

    spec = importlib.util.spec_from_file_location("ev", Path(__file__).with_name("eval_reader.py"))
    ev = importlib.util.module_from_spec(spec)  # type: ignore[arg-type]
    spec.loader.exec_module(ev)  # type: ignore[union-attr]
    s = get_settings()
    token = ev._supabase_login(s.admin_username, s.admin_password)
    if not token:
        return None
    rows = ev._select("samc_sheet_rows", {"sheet": f"in.({','.join(tabs)})"}, token)
    by: dict[tuple[str, str], list] = defaultdict(list)
    for r in rows:
        by[(r["workbook"], r["sheet"])].append((int(r["row_no"]), r.get("cells") or {}))
    out: dict[str, list[dict]] = defaultdict(list)
    for (_wb, sheet), items in by.items():
        out[tabs[sheet]] += _with_groups(items)
    return out


# ---------- 짝 맞추기·비교 ----------
def match_rows(ours: list, gold: list[dict]) -> list[tuple[object, dict]]:
    """같은 B/L + 모델 코드가 정답 한글 제품명(모델넘버)에 들어 있는 행끼리 짝."""
    by_bl: dict[str, list[dict]] = defaultdict(list)
    for g in gold:
        by_bl[_clean(g.get(C_BL))].append(g)
    pairs, used = [], set()
    for r in ours:
        bl, model = _clean(r.text(C_BL)), _clean(r.model)
        if not bl or not model:
            continue
        for g in by_bl.get(bl, []):
            if id(g) not in used and model in _clean(g.get(C_NAME_KO)):
                used.add(id(g))
                pairs.append((r, g))
                break
    return pairs


MANUAL_ADJUST = "실무 수기 조정(서류 값과 다름)"
# 비교에서 빼는 차이: 시점 차이 + 실무가 서류 밖에서 고친 값 (프로그램 오류로도, 맞음으로도 세지 않는다)
TIME_TAGS = ("정답 실적 지금 만료", "신고 당시 없던 실적", MANUAL_ADJUST)
OURS_CORRECT = "정답지 오류(담당자 확인)"


def record_reason(
    gold_cell: object, our_cell: object, known: set[str], declared: object = None
) -> str:
    """실적이 다를 때 이유 태그. 시점 차이(정답 실적 지금 만료·우리 실적이 신고일 뒤 승인)는 따로 센다."""
    if not norm_record(our_cell):
        return "비어 있음"
    decl = records.to_date(str(declared or "")) if declared else None
    _o, our_approved = records.parse_record_cell(str(our_cell or ""))
    if decl and our_approved and our_approved > decl:
        return "신고 당시 없던 실적"
    no, approved = records.parse_record_cell(str(gold_cell or ""))
    if approved and records.is_expired(approved):
        return "정답 실적 지금 만료"
    if no and no not in known:
        return "정답 실적 미등록"
    return "다른 실적 고름"


def why_not_gold(row: object, gold_cell: object, our_cell: object, recs: dict) -> list[str]:
    """'다른 실적 고름'일 때 정답 실적 ↔ 우리 실적을 우리 고르기 규칙 순서대로 비교. 값은 넣지 않는다."""
    g = recs.get(records.parse_record_cell(str(gold_cell or ""))[0])
    o = recs.get(records.parse_record_cell(str(our_cell or ""))[0])
    if not g or not o:
        return ["실적 정보 없음"]
    mats = set(norm_material(row.val(C_MATERIAL)).split(",")) - {""}  # type: ignore[attr-defined]
    maker = norm_maker(row.val(C_MAKER))  # type: ignore[attr-defined]
    gm = {_clean(m) for m in g.materials}
    om = {_clean(m) for m in o.materials}
    out = [
        "정답 실적: 같은 공장" if _clean(g.factory_code) == maker else "정답 실적: 다른 공장 코드",
        "정답 실적: 행 재질 모두 포함" if mats <= gm else "정답 실적: 행 재질 일부 빠짐",
        f"재질 수 정답 {len(gm)} · 우리 {len(om)}",
        f"상태 정답 {g.status} · 우리 {o.status}",
    ]
    if g.approved_on and o.approved_on:
        out.append(
            "승인일: 정답이 더 최근" if g.approved_on > o.approved_on else "승인일: 우리가 더 최근"
        )
    if g.spec_class != o.spec_class:
        out.append("재질 구분 다름")
    return out


class RecordReview(BaseModel):
    verdict: str = "unknown"  # gold | ours | both_ok | unknown
    reason: str = ""
    rule_hint: str = ""


def _rec_facts(rec: object, row: object, mats: set[str], maker: str) -> dict:
    """AI로 보낼 실적 정보. 번호·공장명·주소·모델 코드는 넣지 않는다."""
    model = _clean(row.model)  # type: ignore[attr-defined]
    return {
        "materials": rec.materials,  # type: ignore[attr-defined]
        "spec_class": rec.spec_class,  # type: ignore[attr-defined]
        "approved_on": rec.approved_on,  # type: ignore[attr-defined]
        "expires_on": rec.expires_on,  # type: ignore[attr-defined]
        "status": rec.status,  # type: ignore[attr-defined]
        "same_factory": _clean(rec.factory_code) == maker,  # type: ignore[attr-defined]
        "covers_row": mats <= {_clean(m) for m in rec.materials},  # type: ignore[attr-defined]
        "model_listed": any(_clean(p) == model for p in rec.products),  # type: ignore[attr-defined]
        "model_uses": sum(_clean(u.model) == model for u in rec.uses),  # type: ignore[attr-defined]
        "product_names": rec.product_names,  # type: ignore[attr-defined]
    }


def ai_review(row: object, g: dict, our_cell: object, recs: dict) -> RecordReview | None:
    """'다른 실적 고름' 1행을 OpenAI(core/llm.py)로 평가. 참고 의견이며 일치율에는 섞지 않는다."""
    gr = recs.get(records.parse_record_cell(str(g.get(C_RECORD) or ""))[0])
    orr = recs.get(records.parse_record_cell(str(our_cell or ""))[0])
    if not gr or not orr:
        return None
    mats = set(norm_material(row.val(C_MATERIAL)).split(",")) - {""}  # type: ignore[attr-defined]
    maker = norm_maker(row.val(C_MAKER))  # type: ignore[attr-defined]
    inputs = {
        "row": {
            "materials": sorted(mats),
            "spec_class": row.text(C_SPEC),  # type: ignore[attr-defined]
            "declared_on": str(g.get(C_DECL_DATE) or ""),
        },
        "gold": _rec_facts(gr, row, mats, maker),
        "ours": _rec_facts(orr, row, mats, maker),
        "program_rule": (rank.__doc__ or "").strip(),
    }
    return llm.call_structured("a3_judge/eval_record_choice", 1, inputs, RecordReview)


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% 신뢰구간(윌슨). 표본이 작을 때 '진짜 정확도가 이 범위 안일 가능성이 높다'는 뜻."""
    if not n:
        return (0.0, 0.0)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / d
    return (round(c - h, 3), round(c + h, 3))


def summary(fields: dict, cols: object = None) -> dict:
    """발표용: 칸 묶음(기본 판단 4칸)의 프로그램 값 정확도 + 신뢰구간."""
    n = k = expired = 0
    for col in cols or COMPARE:
        f = fields.get(col) or {}
        n += f.get("compared", 0)
        k += f.get("ai_matched", 0)
        expired += sum((f.get("miss") or {}).get(t, 0) for t in TIME_TAGS)
    out = {"cells": n, "matched": k, "rate": round(k / n, 3) if n else None, "ci95": wilson(k, n)}
    m = n - expired
    out["no_expired"] = {
        "cells": m,
        "matched": k,
        "rate": round(k / m, 3) if m else None,
        "ci95": wilson(k, m),
    }
    return out


def compare(
    pairs: list[tuple[object, dict]],
    recs: dict | None = None,
    use_ai: bool = False,
    ours_correct: set[str] | None = None,
    manual_adjust: set[str] | None = None,
) -> dict:
    recs = recs or {}
    known = set(recs)
    fields = {}
    for col, fn in {**COMPARE, **EXTRA}.items():
        n = ok = ai_ok = edited = 0
        why: Counter = Counter()
        detail = []
        for r, g in pairs:
            want = fn(g.get(col))
            if not want:
                continue
            cell = r.cells.get(col)  # type: ignore[attr-defined]
            got = fn(cell.value if cell else None)
            ai = fn(cell.ai_value if cell else None)  # 프로그램이 낸 값 (사람이 고치기 전)
            n += 1
            oc = ours_correct or set()
            rid = r.row_id  # type: ignore[attr-defined]

            def _hit(keys: set[str], rid: str = rid, col: str = col) -> bool:
                return rid in keys or any(
                    x.startswith(rid + ":") and col.startswith(x.split(":", 1)[1]) for x in keys
                )

            adjusted = got != want and _hit(manual_adjust or set())
            trusted = got != want and not adjusted and _hit(oc)
            ok += int(got == want or trusted)
            ai_ok += int(ai == want or trusted)
            edited += int(bool(cell and cell.final_value is not None))
            if got != want:
                if adjusted:
                    tag = MANUAL_ADJUST
                elif trusted:
                    tag = OURS_CORRECT
                elif col == C_RECORD:
                    tag = record_reason(
                        g.get(col), cell.value if cell else None, known, g.get(C_DECL_DATE)
                    )
                else:
                    tag = "비어 있음" if not got else "값 다름"
                why[tag] += 1
                detail.append(  # PC 안 json에만 (화면에 안 찍음)
                    {
                        "row_id": r.row_id,  # type: ignore[attr-defined]
                        "reason": tag,
                        "declared_on": g.get(C_DECL_DATE),
                        "gold": g.get(col),
                        "ours": cell.value if cell else None,
                        "evidence": [e.model_dump() for e in cell.evidence] if cell else [],
                        "check": why_not_gold(r, g.get(col), cell.value if cell else None, recs)
                        if tag == "다른 실적 고름"
                        else [],
                    }
                )
                if use_ai and tag == "다른 실적 고름":
                    rv = ai_review(r, g, cell.value if cell else None, recs)
                    detail[-1]["ai"] = rv.model_dump() if rv else {"verdict": "AI 못 받음"}
        fair_n = n - sum(why.get(t, 0) for t in TIME_TAGS)
        fields[col] = {
            "compared": n,
            "matched": ok,
            "rate": round(ok / n, 3) if n else None,
            "ai_matched": ai_ok,
            "ai_rate": round(ai_ok / n, 3) if n else None,
            "edited": edited,
            "miss": dict(why),
            "detail": detail,
        }
        if col == C_RECORD and fair_n != n:
            fields[col]["fair_rate"] = round(ai_ok / fair_n, 3) if fair_n else None
    # 신고건 묶음: 짝지은 행 두 개씩, '같은 신고건인가'가 정답과 같은 비율
    n = ok = 0
    for (r1, g1), (r2, g2) in combinations(pairs, 2):
        if r1.declaration_id is None or r2.declaration_id is None:  # type: ignore[attr-defined]
            continue
        n += 1
        ok += int((r1.declaration_id == r2.declaration_id) == (g1["_group"] == g2["_group"]))  # type: ignore[attr-defined]
    fields["신고건 묶음(행 짝)"] = {
        "compared": n,
        "matched": ok,
        "rate": round(ok / n, 3) if n else None,
    }
    return fields


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--xlsx", type=Path, help="PC의 검역이력 엑셀(없으면 Supabase)")
    ap.add_argument(
        "--ai",
        action="store_true",
        help="'다른 실적 고름' 행만 OpenAI로 평가(참고 의견, 일치율과 따로). 기본 끔",
    )
    ap.add_argument(
        "--manual-adjust",
        default="",
        help="실무가 서류 값에 따로 더하는 등 손으로 고친 칸(쉼표, 'row_id:칸 이름 앞부분'). 비교에서 뺀다",
    )
    ap.add_argument(
        "--ours-correct",
        default="",
        help="정답지가 틀리고 우리 값이 맞다고 담당자가 확인한 칸(쉼표). 'row_id:칸 이름 앞부분'(예 abc:재질 구분), row_id만 쓰면 그 행 전부",
    )
    ap.add_argument("--tabs", default="A기업=A,B기업=B", help="시트 탭=화주 id")
    a = ap.parse_args()
    tabs = dict(p.split("=", 1) for p in a.tabs.split(","))

    gold = gold_from_xlsx(a.xlsx, tabs) if a.xlsx else gold_from_supabase(tabs)
    if gold is None:
        print("정답 시트: Supabase 로그인 불가 — .env 관리자 계정 확인 또는 --xlsx 사용")
        return
    result = {}
    for sid in tabs.values():
        ours = work_db.list_rows(sid)
        pairs = match_rows(ours, gold.get(sid, []))
        recs = {r.record_no: r for r in records.list_records(sid)}
        result[sid] = {
            "gold_rows": len(gold.get(sid, [])),
            "our_rows": len(ours),
            "paired": len(pairs),
            "fields": compare(
                pairs,
                recs,
                use_ai=a.ai,
                ours_correct={x.strip() for x in a.ours_correct.split(",") if x.strip()},
                manual_adjust={x.strip() for x in a.manual_adjust.split(",") if x.strip()},
            ),
        }
        result[sid]["summary"] = summary(result[sid]["fields"])
        result[sid]["summary_all"] = summary(result[sid]["fields"], [*COMPARE, *EXTRA])
    out = get_settings().data_path / "eval" / "eval_judge.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")

    for sid, v in result.items():
        print(f"[화주 {sid}] 정답 {v['gold_rows']}행 · 우리 {v['our_rows']}행 · 짝 {v['paired']}행")
        for col, f in v["fields"].items():
            rate = "-" if f["rate"] is None else f"{f['rate'] * 100:.0f}%"
            extra = ""
            if "ai_rate" in f and f["ai_rate"] is not None:
                extra = f" · 프로그램 값만 {f['ai_rate'] * 100:.0f}% · 사람이 고친 칸 {f['edited']}"
            if f.get("fair_rate") is not None:
                extra += f" · 시점 차이·수기 조정 빼면 {f['fair_rate'] * 100:.0f}%"
            print(
                f"  {col[:14]:<14} {f['matched']}/{f['compared']} {rate}{extra} {f.get('miss') or ''}"
            )
            if col in EXTRA:  # 값 대신 형식만 (예시 3개)
                for d in f.get("detail", [])[:3]:
                    print(f"      형식 정답 [{shape(d['gold'])}] ↔ 우리 [{shape(d['ours'])}]")
            for k, d in enumerate(x for x in f.get("detail", []) if x.get("check")):
                print(f"    다른 실적 고름 #{k + 1}: " + " / ".join(d["check"]))
                if "ai" in d:
                    ai = d["ai"]
                    print(
                        f"      AI 판정: {ai.get('verdict')} · 규칙 제안: {ai.get('rule_hint') or '-'}"
                    )
        for label, sm in (("판단 칸", v["summary"]), ("전체 칸", v["summary_all"])):
            if not sm["cells"]:
                continue
            ne = sm["no_expired"]
            print(
                f"  [요약] {label} {sm['cells']}칸 중 {sm['matched']}칸 일치 {sm['rate'] * 100:.0f}%"
                f" (95% 범위 {sm['ci95'][0] * 100:.0f}~{sm['ci95'][1] * 100:.0f}%)"
                f" · 시점 차이·수기 조정 빼면 {ne['matched']}/{ne['cells']} {(ne['rate'] or 0) * 100:.0f}%"
                f" (95% 범위 {ne['ci95'][0] * 100:.0f}~{ne['ci95'][1] * 100:.0f}%)"
            )
    print(f"저장: {out}")


if __name__ == "__main__":
    main()
