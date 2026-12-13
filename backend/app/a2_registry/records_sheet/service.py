"""실적 관리 표(엑셀처럼) · xlsx 내려받기 · 구글 시트 자동 반영. 담당: KHS [신규] A2-2 (HS 요청 12/07)

- 모양(HS 요청 12/07, 회사 실적관리 시트와 같게): 해외제조업소별로 크게 나누고 → 그 안에서 재질별로 작게 나누고
  → 재질 묶음마다 머리글(제품명·검체 재질·부품·색상·실적접수번호·신청일·승인일·만료일·비고) → 실적 줄(최신 승인일이 위)
  → 묶음 사이 빈 줄. 화면·머리글 포함 복사·xlsx·구글 시트가 모두 같은 lines()를 쓴다.
- 실적접수번호(실적의 열쇠, 검역이력·알림 기록과 이어짐) 말고는 모두 고칠 수 있다(12/07 HS 요청).
  제품명=실적 인정 모델, 검체 재질·부품·색상=시험성적서 검체(sample_parts), 비고=메모.
  만료일은 승인일 + 설정 연수로 계산하므로, 만료일을 고치면 승인일을 그만큼 거꾸로 맞춘다.
- 구글 시트: 결과물 드라이브 화주 폴더(검역이력 시트와 같은 곳)에 '실적관리_{화주}사' 1개, 한 방향(프로그램 → 시트).
  값이 그대로면 다시 쓰지 않는다. 폴더 ID는 .env에만(공개 저장소). 화주명은 별칭(A사·B사)으로만.
- 구글 로그인·폴더가 없으면 아무것도 만들지 않고 이유만 돌려준다.
"""

import io
import json
import re
import unicodedata
from datetime import date, datetime

import httpx
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.a2_registry.records import service as records
from app.a2_registry.records_sheet import two_way
from app.a2_registry.records_sheet.fill import _edit1
from app.a3_judge.item_sheet.alias_mask import alias_values
from app.a3_judge.item_sheet.google_sheet import folder_id, shipper_folder
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.record import Record, SamplePart
from app.core.storage import drive, google_auth

DRIVE_FILES = "https://www.googleapis.com/drive/v3/files"
SHEETS_API = "https://sheets.googleapis.com/v4/spreadsheets"
SHEET_MIME = "application/vnd.google-apps.spreadsheet"
# 시트에서 고쳐도 프로그램에 반영된다(양방향, HS 요청 12/11 — two_way.py)
NOTICE = "프로그램 '만료 알림 › 실적 관리'와 서로 반영됩니다 — 여기서 고친 제품명·검체 재질·부품·색상·신청일·승인일·만료일·비고는 프로그램에 저장됩니다(실적접수번호·업소·재질 줄, 줄 추가·삭제는 반영 안 됨, 맨 끝 숨긴 열은 지우지 마세요)."
NO_NAME = "(제품명 없음)"

# (머리글, 고칠 때 바꾸는 값, 목록 칸인지). 값이 None이면 읽기만
#  sample_parts:<칸> = 검체(여러 개)의 재질·부품·색상, expires = 만료일 → 승인일 거꾸로 계산
COLUMNS: list[tuple[str, str | None, bool]] = [
    ("제품명", "products", True),
    ("검체 재질", "sample_parts:material", True),
    ("부품", "sample_parts:part", True),
    ("색상", "sample_parts:color", True),
    ("실적접수번호", None, False),
    ("신청일", "applied_on", False),
    ("승인일", "approved_on", False),
    ("만료일", "expires", False),
    ("비고", "memo", False),
]
HEADERS = [c[0] for c in COLUMNS]
# 비어 있으면 화면·엑셀·구글 시트에 빨간 '확인 필요'(근거를 못 찾은 칸, 채우기는 fill.py). HS 12/07
NEED_HEADS = ("검체 재질", "부품", "색상", "신청일")
NEED_TEXT = "확인 필요"
NEED_COLOR = "FF1744"  # 형광 빨강 칸 + 흰 글씨(HS 요청 12/07 글씨 → 12/08 칸 채우기 → 12/08 형광 빨강, 화면 RecordGrid MISSING_FILL과 같은 색)
# 노란 '확인 필요'(HS 요청 12/08): 비어 있어도 실적 쓰는 데 문제없는 칸. 부품·색상 없이도 검체끼리 구분되면
# (검체 1개 등) 노랑. 검체 재질·신청일, 같은 검체를 그 칸으로만 나눌 수 있는데 빈 부품·색상은 진짜 빠진 자료 → 빨강
SOFT_HEADS = ("부품", "색상")
SOFT_FILL = "FDF6CF"  # 화면 tokens.needInput
SOFT_COLOR = "80580F"  # 화면 tokens.needInputText
# 시험성적서 기준 단위 태그(LSY PR #58: 부위 뒤 '[단위 µg/cm2 | 납 8]', 재질 구분 짐작용). 표에는 숨기고, 부품을 고쳐도 지키게 한다
UNIT_TAG = re.compile(r"\s*\[단위[^\]]*\]")
# 성적서 부위 칸의 깊이 글자('볼 *2.5cm이상', '(2.5 이상)'). 판단(재질 구분)이 쓰도록 저장은 그대로 두고
# 실적 관리 표·시트·엑셀의 '부품' 칸에서만 숨긴다(HS 12/08: 부품 칸엔 진짜 부품 이름만)
SPEC_TAG = re.compile(
    r"\s*\*?\s*\(?\s*\d+(?:\.\d+)?\s*(?:cm|㎝|mm|㎜)?\s*(?:이상|미만|이하|초과)\s*\)?", re.I
)


def part_name(part: str) -> str:
    """보이는 부품 이름: 단위 태그·깊이 글자를 뺀다. 깊이만 있던 칸('(2.5cm 이상)')은 빈 칸 → '확인 필요'."""
    return SPEC_TAG.sub("", UNIT_TAG.sub("", part or "")).strip(" *,")


# 재질 띠 색(재질마다 돌려 씀) · 만료 임박 만료일 칸 · 만료 줄
BAND_COLORS = ["FFE699", "F4CCCC", "D9EAD3", "CFE2F3", "D9D2E9", "FCE5CD"]
HEAD_FILL = "CCCCCC"
SOON_FILL = "F6B26B"
EXPIRED_FILL = "EFEFEF"


def sheet_title(shipper_id: str) -> str:
    return f"실적관리_{shipper_id}사"


def _uniq(items: list[str]) -> str:
    return ", ".join(dict.fromkeys(x.strip() for x in items if x and x.strip()))


def _cell(rec: Record, head: str) -> str:
    parts = rec.sample_parts
    if head == "제품명":
        return _uniq(rec.products) or _uniq(rec.product_names) or NO_NAME
    if head == "검체 재질":
        return _uniq([p.material for p in parts if "검체" not in p.material])
    if head == "부품":
        return _uniq([part_name(p.part) for p in parts])
    if head == "색상":
        return _uniq([p.color for p in parts])
    if head == "실적접수번호":
        return rec.record_no
    if head == "신청일":
        return rec.applied_on or ""
    if head == "승인일":
        return rec.approved_on or ""
    if head == "만료일":
        return rec.expires_on or ""
    if head == "비고":
        return rec.memo or ""
    return ""


def row_values(rec: Record) -> list[str]:
    return [_cell(rec, h) for h in HEADERS]


def factory_label(rec: Record) -> str:
    name, code = rec.factory_name.strip(), rec.factory_code.strip()
    if name and code:
        return f"{name} ({code})"
    return name or code or "해외제조업소 확인 필요"


def material_label(rec: Record) -> str:
    return ", ".join(rec.materials) or "재질 확인 필요"


def _newest(rec: Record) -> str:
    return rec.approved_on or rec.applied_on or ""


def _models(rec: Record) -> list[str]:
    """실적 인정 모델(제품) 목록. 없으면 [''] → 한 행."""
    names = [x.strip() for x in (rec.products or rec.product_names) if x and x.strip()]
    return list(dict.fromkeys(names)) or [""]


def _mkey(model: str) -> str:
    return re.sub(r"[^0-9A-Z가-힣]", "", (model or "").upper())


def _owner(rec: Record, models: list[str]) -> str:
    """모델이 적히지 않은 검체(성적서에서 온 검체)의 모델: 정밀검사로 쓴 모델 → 모델이 하나뿐이면 그것 → 모름('')."""
    keys = {_mkey(m): m for m in models if m}
    for u in rec.uses:
        if u.kind == "정밀" and _mkey(u.model) in keys:
            return keys[_mkey(u.model)]
    named = [m for m in models if m]
    return named[0] if len(named) == 1 else ""


UNKNOWN_MODEL = "검체 모델 확인 필요"


def split_variants(name: str) -> list[str]:
    """쉼표로 여러 색·모델을 적은 제품명 → 하나씩(HS 12/08 'B사 제품명 쉼표 나누기').
    마지막 칸의 '-뒤 글자'는 공통 꼬리로 보고 모두에 붙인다: 'A, B, C-BOWL SET' → A-BOWL SET, B-BOWL SET, C-BOWL SET.
    쉼표가 없으면 그대로 1개."""
    parts = [x.strip() for x in (name or "").split(",") if x.strip()]
    if len(parts) < 2:
        return [name]
    tail = ""
    if "-" in parts[-1]:
        parts[-1], tail = (x.strip() for x in parts[-1].rsplit("-", 1))
    return [f"{x}-{tail}" if tail else x for x in parts]


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^0-9A-Z가-힣]+", (text or "").upper()) if w]


def _near(a: str, b: str) -> bool:
    """낱말이 같거나, 5자 이상이면서 한 글자만 다름(COSTAL ↔ COASTAL 같은 오타)."""
    if a == b:
        return True
    return min(len(a), len(b)) >= 5 and _edit1(a, b)


def _variant_of(sp: SamplePart, variants: list[str]) -> str:
    """검체 색상·부품 글자가 가리키는 변형 1개(꼬리 '-…' 뺀 이름의 낱말이 모두 들어 있어야). 여럿·없음이면 ''."""
    have = _words(f"{sp.color} {sp.part}")
    hits = [
        v
        for v in variants
        if (core := _words(v.rsplit("-", 1)[0] if "-" in v else v))
        and all(any(_near(c, h) for h in have) for c in core)
    ]
    return hits[0] if len(hits) == 1 else ""


def _split_models(rec: Record, models: list[str]) -> tuple[list[str], dict[int, str]]:
    """쉼표 제품명을 변형별 모델로 나눈다. 모델이 적히지 않은 검체가 색상·부품으로 변형에 짝지어질 때만 나눈다
    (짝이 하나도 없으면 세트 제품일 수 있어 그대로 둔다). 짝을 못 찾은 검체는 원래 이름(합친 이름) 행에 남는다.
    돌려주는 것: (새 모델 목록, 검체 번호 → 모델)."""
    out: list[str] = []
    pre: dict[int, str] = {}
    free = [i for i, sp in enumerate(rec.sample_parts) if not sp.model]
    for m in models:
        variants = split_variants(m)
        if len(variants) < 2:
            out.append(m)
            continue
        hit = {
            i: v for i in free if i not in pre and (v := _variant_of(rec.sample_parts[i], variants))
        }
        if not hit:
            out.append(m)
            continue
        pre.update(hit)
        if any(i not in pre for i in free):
            out.append(m)  # 짝 없는 검체는 합친 이름 행에
        out.extend(variants)
    return list(dict.fromkeys(out)), pre


def model_samples(rec: Record) -> list[tuple[str, list[int]]]:
    """[(모델, 그 모델의 검체 번호들)] (HS 요청 12/08: 모델별로 나누고, 모델 안에서 부품별로).
    검체의 모델 = 검체에 적힌 모델(실적DB 제품명) → 같은 실적의 다른 검체가 모두 한 모델이면 그 모델(같은 성적서)
    → 정밀검사 모델 → 모델이 하나뿐이면 그것. 그래도 모르면 '검체 모델 확인 필요' 행에 모은다.
    검체가 없는 모델(서류검사로만 쓴 모델)은 빈 목록."""
    models, pre = _split_models(rec, _models(rec))
    keys = {_mkey(m): m for m in models if m}
    tagged: list[str | None] = []
    for i, sp in enumerate(rec.sample_parts):
        if i in pre:
            tagged.append(pre[i])
            continue
        m = keys.get(_mkey(sp.model)) if sp.model else None
        # 실적 모델 목록에 없던 모델: 영문이 든 이름만(실적DB 제품명 칸에 '폴리아미드 갈색' 같은 글이 있을 때가 있음)
        if sp.model and m is None and re.search(r"[A-Za-z]", sp.model):
            m = sp.model.strip()
            keys[_mkey(m)] = m
        tagged.append(m)
    seen = list(dict.fromkeys(m for m in tagged if m))
    owner = seen[0] if len(seen) == 1 else _owner(rec, models)
    by: dict[str, list[int]] = {m: [] for m in models}
    for i, m in enumerate(tagged):
        m = m or owner or (UNKNOWN_MODEL if [x for x in models if x] else "")
        by.setdefault(m, []).append(i)
    if "" in by and not by[""] and len(by) > 1:
        del by[""]
    return list(by.items())


def _spec_table() -> dict | None:
    from app.a3_judge.spec_class.law_table import law_spec_table

    return law_spec_table() or None


def sample_spec(
    rec: Record, sp: SamplePart, settings=None, model: str = "", table: dict | None = None
) -> str:
    """검체 한 줄의 규격 구분(재질 구분). 계산은 판단과 같은 a3_judge/spec_class/record_spec(성적서 우선, 12/09).
    표시용이라 저장하지 않는다."""
    from app.a3_judge.spec_class.record_spec import sample_spec_info

    return sample_spec_info(rec, sp, settings, model, table).value


def sample_spec_note(
    rec: Record, sp: SamplePart, settings=None, model: str = "", table: dict | None = None
) -> str:
    """근거끼리 다를 때 한 줄('실적DB 기록: … (성적서와 다름)' 등). 없으면 ''."""
    from app.a3_judge.spec_class.record_spec import sample_spec_info

    return sample_spec_info(rec, sp, settings, model, table).note


def _soft_in(samples: list[SamplePart], head: str) -> bool:
    """빈 부품·색상이 노란 '확인 필요'(참고)인지: 이 칸 없이도 같은 모델의 검체끼리 구분되면 노랑(HS 12/08)."""
    if head not in SOFT_HEADS:
        return False
    if len(samples) <= 1:
        return True
    keys = {
        (p.material.strip(), part_name(p.part) if head == "색상" else p.color.strip())
        for p in samples
    }
    return len(keys) == len(samples)


def is_soft(rec: Record, head: str) -> bool:
    return _soft_in(rec.sample_parts, head)


def doc_only_note(owners: list[str]) -> str:
    own = ", ".join(o for o in owners if o and o != UNKNOWN_MODEL)
    return f"서류검사 모델(검체: {own})" if own else "서류검사 모델"


def record_rows(rec: Record, settings=None, table: dict | None = None) -> list[dict]:
    """실적 하나 → 표 행들: 모델마다, 그 모델 안에서 검체(부품)마다 한 행(HS 요청 12/08).
    행: {values, need, soft, sample(검체 번호, 없으면 -1), model, spec}. 실적번호·신청일·승인일·만료일·비고는 반복."""
    base = row_values(rec)
    H = HEADERS.index
    groups = model_samples(rec)
    owners = [m for m, idx in groups if idx]
    has_samples = bool(rec.sample_parts)
    specs = [sample_spec(rec, sp, settings, "", table) for sp in rec.sample_parts]
    fam = list(dict.fromkeys(x for x in specs if x))
    rec_spec = (fam[0] if len(fam) == 1 else "") or rec.spec_class
    # 근거끼리 다를 때 한 줄(성적서 ↔ 실적DB 기록 등, 12/09). 재질 띠의 규격 구분 옆에 보인다
    spec_note = " · ".join(
        dict.fromkeys(
            n for sp in rec.sample_parts if (n := sample_spec_note(rec, sp, settings, "", table))
        )
    )
    out: list[dict] = []
    for model, idx in groups:
        name = model or base[H("제품명")]
        if idx:
            sps = [rec.sample_parts[i] for i in idx]
            for i in idx:
                sp = rec.sample_parts[i]
                vals = list(base)
                vals[H("제품명")] = name
                vals[H("검체 재질")] = "" if "검체" in sp.material else sp.material
                vals[H("부품")] = part_name(sp.part)
                vals[H("색상")] = sp.color
                need = [j for j, h in enumerate(HEADERS) if h in NEED_HEADS and not vals[j]]
                soft = [j for j in need if _soft_in(sps, HEADERS[j])]
                spec = sample_spec(rec, sp, settings, model, table) or rec_spec
                out.append(
                    {
                        "values": vals,
                        "need": need,
                        "soft": soft,
                        "sample": i,
                        "model": model,
                        "spec": spec,
                        "spec_note": spec_note,
                    }
                )
        else:
            vals = list(base)
            vals[H("제품명")] = name
            for h in ("검체 재질", "부품", "색상"):
                vals[H(h)] = ""
            if has_samples:  # 검체는 다른 모델(정밀검사 모델)에 있음 → 빈 검체 칸은 정상
                need = [
                    j
                    for j, h in enumerate(HEADERS)
                    if h in NEED_HEADS and h not in ("검체 재질", "부품", "색상") and not vals[j]
                ]
                if not vals[H("비고")]:
                    vals[H("비고")] = doc_only_note(owners)
            else:
                need = [j for j, h in enumerate(HEADERS) if h in NEED_HEADS and not vals[j]]
            soft = [j for j in need if HEADERS[j] in SOFT_HEADS]
            out.append(
                {
                    "values": vals,
                    "need": need,
                    "soft": soft,
                    "sample": -1,
                    "model": model,
                    "spec": rec_spec,
                    "spec_note": spec_note,
                }
            )
    return out


def grouped(recs: list[Record], settings=None) -> list[dict]:
    """[{factory, materials: [{material, spec, rows: [(Record, 행)…]}]}].
    해외제조업소 → 재질 + 규격 구분 묶음(HS 요청 12/08, 2번 사진처럼). 업소·재질은 이름 순, 묶음 안은 최신 승인일이 위."""
    table = _spec_table()
    by_f: dict[str, dict[tuple[str, str], list[tuple[Record, dict]]]] = {}
    for r in sorted(recs, key=lambda r: (_newest(r), r.record_no), reverse=True):
        for row in record_rows(r, settings, table):
            by_f.setdefault(factory_label(r), {}).setdefault(
                (material_label(r), row["spec"]), []
            ).append((r, row))
    return [
        {
            "factory": f,
            "materials": [
                {"material": m, "spec": sp, "rows": by_f[f][(m, sp)]} for m, sp in sorted(by_f[f])
            ],
        }
        for f in sorted(by_f)
    ]


def lines(recs: list[Record], per_model: bool = True, settings=None) -> list[dict]:
    """화면·복사·엑셀·구글 시트가 같이 쓰는 줄 목록(모두 같은 모양, HS 요청 12/08).
    kind: factory(업소 이름) · material(■ 재질 띠, spec=규격 구분) · header(머리글) · row(모델 × 검체) · blank(묶음 사이).
    per_model은 예전 호출 호환용(늘 모델·검체별 행)."""
    del per_model
    out: list[dict] = []
    band = 0
    for gi, g in enumerate(grouped(recs, settings)):
        if gi:
            out.append({"kind": "blank"})
        out.append({"kind": "factory", "text": g["factory"]})
        for mi, m in enumerate(g["materials"]):
            if mi:
                out.append({"kind": "blank"})
            notes = " · ".join(
                dict.fromkeys(n for _, row in m["rows"] if (n := row.get("spec_note")))
            )
            spec_txt = f"규격 구분: {m['spec']}" if m["spec"] else ""
            out.append(
                {
                    "kind": "material",
                    "text": f"■ {m['material']}",
                    "spec": f"{spec_txt} ({notes})" if spec_txt and notes else spec_txt,
                    "color": BAND_COLORS[band % len(BAND_COLORS)],
                }
            )
            band += 1
            out.append({"kind": "header", "values": HEADERS})
            for r, row in m["rows"]:
                out.append(
                    {
                        "kind": "row",
                        "record_no": r.record_no,
                        "status": r.status,
                        "values": row["values"],
                        "need": row["need"],  # 빈 칸 중 '확인 필요'로 보일 칸 번호
                        "soft": row["soft"],  # 그중 노란색(비어도 문제없음)으로 보일 칸 번호
                        "sample": row["sample"],  # 고칠 때 이 검체만(-1 = 검체 없음 → 새 검체)
                        "model": row["model"],  # 고칠 때 이 모델만
                    }
                )
    return _mask(out)


def _mask(ls: list[dict]) -> list[dict]:
    """화주명은 별칭(A사·B사)으로만(칸 글자 전체 한 번에)."""
    flat = [[x.get("text", ""), x.get("spec", ""), *x.get("values", [])] for x in ls]
    masked = alias_values(flat)
    for x, m in zip(ls, masked, strict=True):
        if "text" in x:
            x["text"] = m[0]
        if "spec" in x:
            x["spec"] = m[1]
        if "values" in x and x["kind"] == "row":
            x["values"] = m[2:]
    return ls


def plain_rows(ls: list[dict]) -> list[list[str]]:
    """복사·시트용 2차원 값. 재질 띠의 규격 구분은 맨 끝 칸에."""
    n = len(HEADERS)
    out: list[list[str]] = []
    for x in ls:
        k = x["kind"]
        if k == "blank":
            out.append([""] * n)
        elif k == "factory":
            out.append([x["text"]] + [""] * (n - 1))
        elif k == "material":
            out.append([x["text"]] + [""] * (n - 2) + [x["spec"]])
        else:
            out.append(list(x["values"]))
    return out


def _text_width(text: str) -> int:
    """글자 폭(한글·전각 2, 나머지 1). 여러 줄이면 가장 긴 줄."""
    return max(
        (
            sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in line)
            for line in text.splitlines() or [""]
        ),
        default=0,
    )


def column_widths(ls: list[dict], lo: int = 8, hi: int = 60) -> list[int]:
    """열마다 머리글·실적 행 글자 폭에 맞춘 너비(엑셀 글자 단위, lo~hi). 업소·재질 띠 줄은 넓게 걸쳐 쓰므로 뺀다.
    빈 칸은 '확인 필요'로 보이므로 그 글자로 잰다. 팀원 요청 12/08."""
    n = len(HEADERS)
    w = [_text_width(h) for h in HEADERS]
    for x in ls:
        if x["kind"] != "row":
            continue
        need = set(x.get("need", []))
        for i, v in enumerate(x["values"][:n]):
            w[i] = max(w[i], _text_width(v or (NEED_TEXT if i in need else "")))
    return [min(hi, max(lo, v + 2)) for v in w]


def _records(shipper_id: str) -> list[Record]:
    return records.list_records(shipper_id)


def _settings(shipper_id: str):
    """화주 설정(실적별 재질 구분 고정 읽기용). 못 읽으면 None."""
    from app.a4_settings.engine.service import get_rules

    try:
        return get_rules(shipper_id)
    except Exception:  # noqa: BLE001 — 설정이 없어도 표는 보인다
        return None


def table(shipper_id: str) -> dict:
    """화면 표: {columns, editable(칸 이름 → Record 칸), list_columns, lines, counts}"""
    recs = _records(shipper_id)
    counts = {"all": len(recs)}
    for st in ("유효", "만료 임박", "만료"):
        counts[st] = sum(1 for r in recs if r.status == st)
    return {
        "columns": HEADERS,
        "editable": {h: f for h, f, _ in COLUMNS if f},
        "list_columns": [h for h, f, li in COLUMNS if li],
        "lines": lines(recs, settings=_settings(shipper_id)),
        "counts": counts,
    }


def _items(text: str) -> list[str]:
    return list(dict.fromkeys(x.strip() for x in text.replace("\n", ",").split(",") if x.strip()))


def _set_part(p: SamplePart, attr: str, value: str) -> None:
    """부품을 고칠 때는 숨긴 단위 태그·깊이 글자를 그대로 붙여 둔다(재질 구분 짐작이 사라지지 않게)."""
    if attr == "part":
        old = p.part or ""
        tag = " ".join(
            x.strip() for x in [*SPEC_TAG.findall(UNIT_TAG.sub("", old)), *UNIT_TAG.findall(old)]
        )
        value = f"{part_name(value)} {tag}".strip()
    setattr(p, attr, value)


def _parts_change(rec: Record | None, attr: str, text: str) -> dict:
    """검체 칸 고치기: 값 1개면 모든 검체에, 여러 개면 검체 순서대로(모자라면 검체를 늘림). 비우면 그 칸만 비움."""
    parts = [p.model_copy() for p in (rec.sample_parts if rec else [])]
    items = _items(text)
    if len(items) <= 1:
        if not parts and items:
            parts = [SamplePart()]
        for p in parts:
            _set_part(p, attr, items[0] if items else "")
    else:
        while len(parts) < len(items):
            parts.append(SamplePart())
        for i, p in enumerate(parts):
            _set_part(p, attr, items[i] if i < len(items) else "")
    return {"sample_parts": parts}


def _date(head: str, text: str) -> date | None:
    d = records.to_date(text) if text else None
    if text and not d:
        raise AppError("invalid_input", f"{head}은 YYYY-MM-DD로 적어 주세요: {text}")
    return d


def _one_sample_change(rec: Record | None, attr: str, text: str, sample: int, model: str) -> dict:
    """모델 × 검체 행에서 고친 검체 칸: 그 검체만 바꾼다. 검체가 없는 행(-1)이면 그 모델의 검체를 새로 만든다(HS 12/08)."""
    parts = [p.model_copy() for p in (rec.sample_parts if rec else [])]
    if 0 <= sample < len(parts):
        _set_part(parts[sample], attr, text)
    elif text:
        sp = SamplePart(model="" if model == UNKNOWN_MODEL else model)
        _set_part(sp, attr, text)
        parts.append(sp)
    return {"sample_parts": parts}


def _model_change(rec: Record | None, old: str, text: str) -> dict:
    """모델 × 검체 행에서 고친 제품명: 그 모델 이름만 바꾸고, 그 모델에 붙은 검체의 모델도 같이 바꾼다."""
    new = "" if text == NO_NAME else text
    prods = list(rec.products if rec else [])
    whole = next((p for p in prods if old and old != p and old in split_variants(p)), None)
    if whole:  # 쉼표 제품명에서 나눈 모델을 고치면 합친 이름 대신 나눈 이름들로 저장
        i = prods.index(whole)
        prods[i : i + 1] = split_variants(whole)
    if old and old in prods:
        prods = [new if p == old else p for p in prods if p != old or new]
    elif new and new not in prods:
        prods.append(new)
    parts = [p.model_copy() for p in (rec.sample_parts if rec else [])]
    for p in parts:
        if old and p.model and _mkey(p.model) == _mkey(old):
            p.model = new
    return {"products": list(dict.fromkeys(prods)), "sample_parts": parts}


def to_change(
    head: str,
    text: str,
    rec: Record | None = None,
    sample: int | None = None,
    model: str | None = None,
) -> dict:
    """표 칸 하나의 글자 → records.update_record에 넘길 값. 고칠 수 없는 칸이면 오류.
    rec: 지금 실적(검체 칸은 기존 검체 위에 고친다). sample·model: 모델 × 검체 행이면 그 검체·모델만(HS 12/08)."""
    hit = next((c for c in COLUMNS if c[0] == head), None)
    if not hit or not hit[1]:
        raise AppError("invalid_input", f"고칠 수 없는 칸: {head}")
    _, field, is_list = hit
    text = text.strip()
    if field.startswith("sample_parts:"):
        if sample is not None:
            return _one_sample_change(rec, field.split(":", 1)[1], text, sample, model or "")
        return _parts_change(rec, field.split(":", 1)[1], text)
    if field == "products" and model is not None:
        return _model_change(rec, model, text)
    if field == "memo" and text.startswith("서류검사 모델"):
        return {"memo": ""}  # 화면에만 보이는 안내 글자
    if field == "expires":
        # 만료일 = 승인일 + 설정 연수(RECORD_VALID_YEARS) → 승인일 = 만료일 - 연수. 근거·연수는 records.service 주석
        d = _date(head, text)
        if not d:
            return {"approved_on": None}
        y = get_settings().record_valid_years
        try:
            back = d.replace(year=d.year - y)
        except ValueError:  # 2월 29일
            back = d.replace(year=d.year - y, day=28)
        return {"approved_on": back.isoformat()}
    if is_list:
        if text == NO_NAME:
            text = ""
        return {field: _items(text)}
    if field in ("applied_on", "approved_on"):
        d = _date(head, text)
        return {field: d.isoformat() if d else None}
    return {field: text}


def export_xlsx(shipper_id: str) -> tuple[str, bytes]:
    """회사 실적관리 시트 모양: 업소 → ■ 재질 띠 → 머리글 → 실적(최신이 위) → 빈 줄."""
    ls = lines(_records(shipper_id), settings=_settings(shipper_id))
    n = len(HEADERS)
    wb = Workbook()
    ws = wb.active
    ws.title = "실적관리"
    thin = Side(style="thin", color="000000")
    box = Border(left=thin, right=thin, top=thin, bottom=thin)
    exp = HEADERS.index("만료일") + 1
    for i, x in enumerate(ls, start=1):
        k = x["kind"]
        if k == "factory":
            ws.cell(i, 1, x["text"]).font = Font(bold=True, size=11)
        elif k == "material":
            ws.cell(i, 1, x["text"]).font = Font(bold=True, size=12)
            if x["spec"]:
                c = ws.cell(i, n, x["spec"])
                c.font = Font(italic=True)
                c.alignment = Alignment(horizontal="right")
            for col in range(1, n + 1):
                ws.cell(i, col).fill = PatternFill("solid", fgColor=x["color"])
                ws.cell(i, col).border = Border(top=thin, bottom=thin)
        elif k == "header":
            for col, h in enumerate(HEADERS, start=1):
                c = ws.cell(i, col, h)
                c.font = Font(bold=True)
                c.fill = PatternFill("solid", fgColor=HEAD_FILL)
                c.alignment = Alignment(horizontal="center", vertical="center")
                c.border = box
        elif k == "row":
            need = set(x.get("need", []))
            soft = set(x.get("soft", []))
            for col, v in enumerate(x["values"], start=1):
                c = ws.cell(i, col, v or (NEED_TEXT if col - 1 in need else v))
                c.number_format = "@"  # 번호·날짜가 숫자로 바뀌지 않게
                c.border = box
                c.alignment = Alignment(vertical="center", wrap_text=True)
                if col - 1 in soft:
                    c.font = Font(bold=True, color=SOFT_COLOR)
                    c.fill = PatternFill("solid", fgColor=SOFT_FILL)
                elif col - 1 in need:
                    c.font = Font(bold=True, color="FFFFFF")
                    c.fill = PatternFill("solid", fgColor=NEED_COLOR)
                if x["status"] == "만료":
                    c.fill = PatternFill("solid", fgColor=EXPIRED_FILL)
                    c.font = Font(strike=True, color="808080")
            if x["status"] == "만료 임박":
                c = ws.cell(i, exp)
                c.fill = PatternFill("solid", fgColor=SOON_FILL)
                c.font = Font(bold=True)
    for i, w in enumerate(column_widths(ls), start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = w
    buf = io.BytesIO()
    wb.save(buf)
    name = f"실적관리_{shipper_id}사_{datetime.now():%Y%m%d}.xlsx"
    return name, buf.getvalue()


# ---- 구글 시트 ----


def _call(method: str, url: str, h: dict[str, str], **kw) -> dict:
    try:
        r = drive.google_request(method, url, split=False, headers=h, timeout=30, **kw)
    except httpx.HTTPError as e:
        raise AppError(
            "google_unreachable", f"구글에 접속하지 못했습니다: {type(e).__name__}", 502
        ) from None
    if r.status_code >= 400:
        try:
            msg = r.json().get("error", {}).get("message", "")
        except ValueError:
            msg = ""
        raise AppError("google_error", f"구글 오류 {r.status_code}: {msg}".strip(), 502)
    return r.json() if r.content else {}


def _cache_path():
    return get_settings().data_path / "record_sheets.json"


def _load() -> dict:
    try:
        return json.loads(_cache_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _store(data: dict) -> None:
    p = _cache_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def _find_or_create(shipper_id: str, folder: str, h: dict[str, str]) -> tuple[str, str]:
    hit = _load().get(shipper_id) or {}
    if hit.get("folder") == folder and hit.get("id"):
        try:
            got = _call(
                "GET",
                f"{DRIVE_FILES}/{hit['id']}",
                h,
                params={"supportsAllDrives": "true", "fields": "id,webViewLink,trashed"},
            )
            if not got.get("trashed"):
                return got["id"], got.get("webViewLink", "")
        except AppError:  # 지워졌거나 권한이 바뀜 → 다시 찾기
            pass
    title = sheet_title(shipper_id)
    q = f"name = '{title}' and '{folder}' in parents and mimeType = '{SHEET_MIME}' and trashed = false"
    found = _call(
        "GET",
        DRIVE_FILES,
        h,
        params={
            "q": q,
            "fields": "files(id,webViewLink)",
            "supportsAllDrives": "true",
            "includeItemsFromAllDrives": "true",
        },
    ).get("files", [])
    if found:
        sid, url = found[0]["id"], found[0].get("webViewLink", "")
    else:
        made = _call(
            "POST",
            DRIVE_FILES,
            h,
            params={"supportsAllDrives": "true", "fields": "id,webViewLink"},
            json={"name": title, "mimeType": SHEET_MIME, "parents": [folder]},
        )
        sid, url = made["id"], made.get("webViewLink", "")
    data = _load()
    data[shipper_id] = {"folder": folder, "id": sid, "url": url}
    _store(data)
    return sid, url


def sheet_values(ls: list[dict], now: str, ids: list[str] | None = None) -> list[list[str]]:
    """1행 안내(반영 시각) · 2행 빈 줄 · 3행부터 lines(). ids가 있으면 맨 끝(숨긴 열)에 행 id(양방향)."""
    rows = plain_rows(ls)
    for x, row in zip(ls, rows, strict=True):
        for i in x.get("need", []):
            row[i] = row[i] or NEED_TEXT
    if ids is not None:
        rows = [[*row, i] for row, i in zip(rows, ids, strict=True)]
    return [[f"{NOTICE} (반영 {now})"], [""], *rows]


EDIT_COLS = [k for k, (_, f, _) in enumerate(COLUMNS) if f]  # 시트에서 고치면 가져오는 칸
ID_COL = len(HEADERS)  # 숨긴 '행 id' 열(0부터)


def _read_sheet(sid: str, h: dict[str, str]) -> list[list[object]]:
    """시트 3행부터 지금 값(글자 그대로)."""
    body = _call(
        "GET",
        f"{SHEETS_API}/{sid}/values/A{TOP + 1}:ZZ",
        h,
        params={"valueRenderOption": "FORMATTED_VALUE"},
    )
    return body.get("values") or []


def _pull(shipper_id: str, sid: str, h: dict[str, str], ls: list[dict]) -> tuple[int, int]:
    """시트에서 고친 칸 → 프로그램 저장(화면에서 고친 것과 같은 길). → (저장한 칸 수, 충돌 수)."""
    base = (_load().get(shipper_id) or {}).get("base") or {}
    if not base:
        return 0, 0  # 처음(아직 기억한 값 없음): 가져오지 않고 시트를 프로그램 값으로 맞춘다
    ids = two_way.ids_of(ls)
    now = two_way.now_rows(ls, ids, NEED_TEXT)
    edits, conflicts = two_way.diff(base, _read_sheet(sid, h), now, EDIT_COLS, ID_COL, NEED_TEXT)
    if not edits:
        return 0, conflicts
    where = {i: x for x, i in zip(ls, ids, strict=True) if i}
    by_no: dict[str, list[tuple[str, int, str]]] = {}
    for rid, k, v in edits:
        by_no.setdefault(where[rid]["record_no"], []).append((rid, k, v))
    saved = 0
    for no, cells in by_no.items():
        rec = next((r for r in _records(shipper_id) if r.record_no == no), None)
        if rec is None:
            continue
        work, changes = rec, {}
        for rid, k, v in cells:
            x = where[rid]
            try:
                ch = to_change(HEADERS[k], v, work, x["sample"], x["model"])
            except AppError:
                continue  # 날짜 형식이 틀린 칸 등: 가져오지 않고 다음 반영 때 프로그램 값으로 돌아간다
            work = work.model_copy(update=ch)
            changes.update(ch)
            saved += 1
        if changes:
            records.update_record(no, changes)
    if saved:
        # 화면 저장과 같이 검역이력 다시 판단(위에서 import하면 순환 import라 여기서)
        from app.a1_history.fill import service as fill_service

        fill_service.fill(shipper_id)
    return saved, conflicts


TOP = 2  # 시트에서 lines()가 시작하는 행(0부터)


def _format(sid: str, h: dict[str, str], ls: list[dict]) -> None:
    gid = (
        _call("GET", f"{SHEETS_API}/{sid}", h, params={"fields": "sheets.properties.sheetId"})
        .get("sheets", [{}])[0]
        .get("properties", {})
        .get("sheetId", 0)
    )
    n = len(HEADERS)
    exp = HEADERS.index("만료일")

    def rgb(hex_color: str) -> dict:
        return {
            k: int(hex_color[i : i + 2], 16) / 255
            for k, i in (("red", 0), ("green", 2), ("blue", 4))
        }

    def rng(r: int, c0: int = 0, c1: int = n) -> dict:
        return {
            "sheetId": gid,
            "startRowIndex": TOP + r,
            "endRowIndex": TOP + r + 1,
            "startColumnIndex": c0,
            "endColumnIndex": c1,
        }

    def fmt(r: int, f: dict, fields: str, c0: int = 0, c1: int = n) -> dict:
        return {
            "repeatCell": {
                "range": rng(r, c0, c1),
                "cell": {"userEnteredFormat": f},
                "fields": f"userEnteredFormat({fields})",
            }
        }

    solid = {"style": "SOLID"}
    reqs: list[dict] = [
        {  # 전체 모양·테두리 지우기
            "repeatCell": {
                "range": {"sheetId": gid, "startRowIndex": 0, "endRowIndex": TOP + len(ls) + 300},
                "cell": {"userEnteredFormat": {}},
                "fields": "userEnteredFormat",
            }
        },
        {
            "updateBorders": {
                "range": {
                    "sheetId": gid,
                    "startRowIndex": 0,
                    "endRowIndex": TOP + len(ls) + 300,
                    "startColumnIndex": 0,
                    "endColumnIndex": n,
                },
                "top": {"style": "NONE"},
                "bottom": {"style": "NONE"},
                "left": {"style": "NONE"},
                "right": {"style": "NONE"},
                "innerHorizontal": {"style": "NONE"},
                "innerVertical": {"style": "NONE"},
            }
        },
    ]
    for r, x in enumerate(ls):
        k = x["kind"]
        if k == "factory":
            reqs.append(fmt(r, {"textFormat": {"bold": True}}, "textFormat", 0, 1))
        elif k == "material":
            reqs.append(
                fmt(
                    r,
                    {"backgroundColor": rgb(x["color"]), "textFormat": {"bold": True}},
                    "backgroundColor,textFormat",
                )
            )
            reqs.append(
                fmt(
                    r,
                    {"textFormat": {"italic": True}, "horizontalAlignment": "RIGHT"},
                    "textFormat,horizontalAlignment",
                    n - 1,
                    n,
                )
            )
        elif k == "header":
            reqs.append(
                fmt(
                    r,
                    {
                        "backgroundColor": rgb(HEAD_FILL),
                        "textFormat": {"bold": True},
                        "horizontalAlignment": "CENTER",
                    },
                    "backgroundColor,textFormat,horizontalAlignment",
                )
            )
        elif k == "row":
            if x["status"] == "만료":
                reqs.append(
                    fmt(
                        r,
                        {
                            "backgroundColor": rgb(EXPIRED_FILL),
                            "textFormat": {"strikethrough": True},
                        },
                        "backgroundColor,textFormat",
                    )
                )
            elif x["status"] == "만료 임박":
                reqs.append(
                    fmt(
                        r,
                        {"backgroundColor": rgb(SOON_FILL), "textFormat": {"bold": True}},
                        "backgroundColor,textFormat",
                        exp,
                        exp + 1,
                    )
                )
            for c in x.get("need", []):
                soft = c in x.get("soft", [])
                reqs.append(
                    fmt(
                        r,
                        {
                            "textFormat": {
                                "bold": True,
                                "foregroundColor": rgb(SOFT_COLOR if soft else "FFFFFF"),
                            },
                            "backgroundColor": rgb(SOFT_FILL if soft else NEED_COLOR),
                        },
                        "textFormat,backgroundColor",
                        c,
                        c + 1,
                    )
                )
        if k in ("header", "row"):
            reqs.append(
                {
                    "updateBorders": {
                        "range": rng(r),
                        "top": solid,
                        "bottom": solid,
                        "left": solid,
                        "right": solid,
                        "innerVertical": solid,
                    }
                }
            )
    for c, w in enumerate(
        column_widths(ls)
    ):  # 글자 폭에 맞춘 열 너비(엑셀과 같은 기준, 1글자 ≈ 7px)
        reqs.append(
            {
                "updateDimensionProperties": {
                    "range": {
                        "sheetId": gid,
                        "dimension": "COLUMNS",
                        "startIndex": c,
                        "endIndex": c + 1,
                    },
                    "properties": {"pixelSize": w * 7 + 10},
                    "fields": "pixelSize",
                }
            }
        )
    reqs.append(  # 행 id 열 숨기기(양방향, two_way.py)
        {
            "updateDimensionProperties": {
                "range": {
                    "sheetId": gid,
                    "dimension": "COLUMNS",
                    "startIndex": ID_COL,
                    "endIndex": ID_COL + 1,
                },
                "properties": {"hiddenByUser": True},
                "fields": "hiddenByUser",
            }
        }
    )
    _call("POST", f"{SHEETS_API}/{sid}:batchUpdate", h, json={"requests": reqs})


def sync(shipper_id: str) -> dict:
    """{ok, reason} 또는 {ok, title, url, rows, at, pulled, conflicts}.
    시트에서 고친 칸을 먼저 프로그램에 저장(pulled)한 뒤, 화주 실적 전체를 매번 시트에 덮어쓴다(건너뛰지 않음)."""
    from app.core.config import ON_VERCEL

    # 배포(Vercel)의 DB는 임시(/tmp)라 비어 있거나 일부만 있다 → 그 값으로 시트를 덮으면 실제 시트가 지워진다(HS 12/13)
    if ON_VERCEL:
        return {"ok": False, "reason": "배포 사이트에서는 시트에 반영하지 않습니다(PC 프로그램에서만 반영)."}
    # 프로그램에 실적이 하나도 없으면 시트를 비우지 않는다(빈 DB로 시트를 지우는 사고 방지)
    if not _records(shipper_id):
        return {"ok": False, "reason": "프로그램에 실적이 없어 시트를 덮어쓰지 않았습니다."}
    root = folder_id()
    if not root:
        return {
            "ok": False,
            "reason": "결과물 드라이브 폴더(DRIVE_WRITE_FOLDER_ID)가 .env에 없습니다.",
        }
    h = google_auth.headers()
    if not h:
        return {"ok": False, "reason": "구글 로그인 필요(token.json 없음 또는 만료)."}
    # 배포(Vercel)는 실적 DB가 서버마다 비어 있다(/tmp). 거기서 '프로그램 값으로 덮어쓰기'를 하면 실제 시트가 비워진다
    # (HS 12/13 배포에서 B사 실적관리 시트가 빈 채로 덮임) → 배포 서버는 시트에 쓰지 않는다
    from app.core.config import ON_VERCEL

    if ON_VERCEL:
        return {
            "ok": False,
            "reason": "배포 서버에서는 구글 시트에 쓰지 않습니다(이 PC 프로그램에서만 반영).",
        }
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    folder = shipper_folder(root, shipper_id, h)
    sid, url = _find_or_create(shipper_id, folder, h)
    # 1) 시트에서 고친 칸을 먼저 프로그램에 저장(양방향, HS 12/11). 시트를 못 읽으면 덮어쓰지 않는다(고친 값을 잃지 않게)
    try:
        pulled, conflicts = _pull(
            shipper_id, sid, h, lines(_records(shipper_id), settings=_settings(shipper_id))
        )
    except AppError as e:
        return {"ok": False, "reason": f"시트를 읽지 못해 반영하지 않았습니다: {e.message}"}
    # 2) 건너뛰지 않고 매번 프로그램 값으로 시트 전체를 다시 쓴다(HS 12/11: "앞으로도 똑같이 유지해 건너뛰지 말고")
    recs = _records(shipper_id)
    if not recs and any(any(str(c).strip() for c in row) for row in _read_sheet(sid, h)):
        # 프로그램에 실적이 하나도 없는데 시트에는 줄이 있다 → 비우지 않는다(다른 PC·빈 DB에서 시트를 지우는 사고 방지)
        return {
            "ok": False,
            "reason": "프로그램에 실적이 없어 시트를 비우지 않았습니다(시트 내용 그대로 둠).",
        }
    ls = lines(recs, settings=_settings(shipper_id))
    ids = two_way.ids_of(ls)
    want = sheet_values(ls, now, ids)
    out = {
        "ok": True,
        "title": sheet_title(shipper_id),
        "url": url,
        "rows": len(recs),
        "at": now,
        "pulled": pulled,
        "conflicts": conflicts,
    }
    _call("POST", f"{SHEETS_API}/{sid}/values/A1:ZZ:clear", h, json={})
    # 글자 그대로(RAW): 실적번호·날짜가 숫자·날짜로 바뀌지 않게
    _call(
        "PUT",
        f"{SHEETS_API}/{sid}/values/A1",
        h,
        params={"valueInputOption": "RAW"},
        json={"range": "A1", "majorDimension": "ROWS", "values": want},
    )
    data = _load()
    data.setdefault(shipper_id, {})["base"] = two_way.now_rows(ls, ids, NEED_TEXT)
    _store(data)
    try:  # 색·테두리는 보기용이라 실패해도 값 반영은 성공
        _format(sid, h, ls)
    except AppError:
        pass
    return out
