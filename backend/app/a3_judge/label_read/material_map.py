"""라벨 '재질' 칸 글자 → 재질 코드명. 순수 함수(AI 없음). 담당: LSY [신규] A3-1

11/30 A사 라벨 확인: 재질 칸은 대개 코드명 모양으로 적힌다
  "금속제(스테인레스 스틸), 불소수지, 고무제, 무착색유리제(오븐용)" / "도자기제" / "304 스테인리스. 강화유리"(OCR)
순서:
1) 나누기: 괄호 밖의 , ， / · 그리고 OCR이 쉼표를 마침표로 읽은 '. '
2) 다듬기: 맨 앞 등급 숫자·SUS 번호 떼기('304 스테인리스' → '스테인리스'), 띄어쓰기 정리
3) 맞추기(앞에서 맞으면 끝):
   a. 공식 코드명 목록에 그대로 있음
   b. 약어표(Supabase material_aliases)
   c. 표기 차이·세부 핵심어(material/equiv.py: '불소수지' = '금속제(불소수지도장)', '스테인리스' = '스테인레스')
   d. 라벨이 '바탕제(세부)' 꼴이면 세부를 다시 a~c로('금속제(스테인레스 스틸)' → 세부 '스테인레스 스틸')
   후보가 여럿이면 고르지 않는다(모름).
   e. 그래도 못 맞추고 띄어쓰기가 있으면, OCR이 쉼표를 빠뜨린 것으로 보고 낱말마다 다시 맞춘다
      ('고무제 불소수지' → '고무제' + '불소수지', 12/01 시험: 라벨엔 쉼표가 있었음). 낱말마다 재질로
      보일 때만(코드명·후보가 있거나 '…제'로 끝남) 나눈다.
4) 못 맞춘 말 → unknown(나중에 AI 후보로만, ai_material). 맞춘 것도 담당자 확인 전까지는 근거·후보일 뿐 재질 칸을 바꾸지 않는다.
"""

import re

from pydantic import BaseModel
from pydantic import Field as PField

from app.a3_judge.material.codes import split_materials
from app.a3_judge.material.equiv import compare, split_code_name, squash

GRADE_RE = re.compile(r"^(?:SUS\s*)?\d{2,4}(?:[-/]\d+)?\s+", re.I)  # '304 ', 'SUS304 ', '18-8 '


class MappedTerm(BaseModel):
    raw: str  # 라벨 글자(다듬은 것)
    code_name: str = ""  # 맞춘 재질 코드명(없으면 빈 글자)
    how: str = ""  # 코드명 그대로 · 약어표 · 표기 차이 · 세부 · 후보 여러 개
    covered: bool = False  # 맨 바탕 이름('금속제')이 같이 맞춘 세부 코드명에 이미 들어감(12/09)


class MaterialMap(BaseModel):
    terms: list[MappedTerm] = PField(default_factory=list)

    @property
    def code_names(self) -> list[str]:
        """맞춘 코드명(중복 없이, 가나다 순 — RULES 11-4 재질 칸 적는 법)."""
        return sorted({t.code_name for t in self.terms if t.code_name})

    @property
    def unknown(self) -> list[str]:
        return [t.raw for t in self.terms if not t.code_name and not t.covered]


def split_label_materials(text: str) -> list[str]:
    """괄호 밖 , ， / · 와 '. '(OCR이 쉼표를 마침표로 읽음)에서 나눈다."""
    out: list[str] = []
    for part in split_materials(text or ""):
        out += [p.strip() for p in re.split(r"\.\s+", part) if p.strip()]
    return [t.strip(" .") for t in out if t.strip(" .")]


def tidy(term: str) -> str:
    t = GRADE_RE.sub("", term.strip())
    return re.sub(r"\s+", " ", t).strip()


def _one(term: str, known: set[str], aliases: dict[str, str]) -> tuple[str, str]:
    """(코드명, 어떻게). 못 맞추면 ('', 이유)."""
    by_squash = {squash(n): n for n in known}
    if squash(term) in by_squash:
        return by_squash[squash(term)], "코드명 그대로"
    lower = {k.lower(): v for k, v in aliases.items()}
    if term.lower() in lower:
        return lower[term.lower()], "약어표"
    hits = sorted({n for n in known if compare(term, n, aliases, known) == "same"})
    if len(hits) == 1:
        return hits[0], "표기 차이"
    if len(hits) > 1:
        return "", "후보 여러 개: " + ", ".join(hits)
    return "", ""


def map_label_materials(
    text: str, known: set[str] | frozenset[str], aliases: dict[str, str] | None = None
) -> MaterialMap:
    known_set, al = set(known), aliases or {}
    out = MaterialMap()
    for raw in split_label_materials(text):
        term = tidy(raw)
        mapped = _map_term(term, known_set, al)
        if mapped.how not in ("코드명 그대로", "약어표"):  # 정확히 맞은 게 아니면 나눠 보기
            parts = _ocr_split(term, known_set, al)
            if parts:
                out.terms += parts
                continue
        out.terms.append(mapped)
    _mark_covered(out.terms)
    return out


def _mark_covered(terms: list[MappedTerm]) -> None:
    """못 맞춘 맨 바탕 이름('금속제')이 같이 맞춘 코드명 '금속제(…)'의 바탕이면 '세부 재질에 포함'으로(12/09 LSY).
    공식 코드명에 맨 '금속제'는 없다(12/09 확인) — 성적서 쪽 material/resolve.to_code_names와 같은 규칙."""
    for t in terms:
        if t.code_name:
            continue
        inner = [
            m.code_name for m in terms if m.code_name and split_code_name(m.code_name)[0] == t.raw
        ]
        if inner:
            t.covered, t.how = True, f"세부 재질에 포함({', '.join(sorted(set(inner)))})"


def _map_term(term: str, known: set[str], al: dict[str, str]) -> MappedTerm:
    name, how = _one(term, known, al)
    if not name:
        # 통째로 못 맞추거나 후보가 여럿이어도 세부로 다시 본다(12/01 실제 라벨: '금속제(스테인레스 스틸)'이
        # 스테인레스·스테인레스합금제 등 여러 후보에 걸려 세부를 안 보던 것)
        _base, detail = split_code_name(term)
        if detail:  # '금속제(스테인레스 스틸)' → 세부 '스테인레스 스틸'로 다시
            d_name, d_how = _one(tidy(detail), known, al)
            if d_name:
                name, how = d_name, f"세부({detail})로 맞춤"
            elif not how:
                how = d_how
    if not name:
        name, how = _ocr_last_char(term, known) or (name, how)
    return MappedTerm(raw=term, code_name=name, how=how or "못 맞춤")


def _ocr_last_char(term: str, known: set[str]) -> tuple[str, str] | None:
    """OCR이 끝 글자 '제'를 숫자·다른 한 글자로 읽은 경우('도자기4' → '도자기제', 12/09 B사 라벨).
    끝 한 글자만 '제'로 바꿔 공식 코드명과 똑같을 때만. 재질 칸에 저절로 넣지 않는다(담당자가 누를 때만)."""
    if len(term) < 3 or term.endswith("제"):
        return None
    guess = term[:-1] + "제"
    if guess in known:
        return guess, f"OCR 오타 추정('{term}' → '{guess}') → 확인 필요"
    return None


def _ocr_split(term: str, known: set[str], al: dict[str, str]) -> list[MappedTerm]:
    """괄호 밖 띄어쓰기로 나눈 낱말이 모두 재질로 보이면 나눠서 맞춘다(OCR 쉼표 누락). 아니면 []."""
    if "(" in term or " " not in term:
        return []
    words = term.split()
    got = [_map_term(w, known, al) for w in words]
    looks = all(m.code_name or m.how != "못 맞춤" or m.raw.endswith("제") for m in got)
    if not looks:
        return []
    for m in got:
        m.how = f"{m.how} · 쉼표 없이 붙어 있어 나눔"
    return got
