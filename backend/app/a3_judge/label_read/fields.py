"""라벨 글자 줄 → 항목. 화주 정보 항목은 버리고, 나머지도 화주명 목록으로 가린다. 순수 함수. 담당: LSY [신규]

라벨 예(전기용품·생활용품 안전관리법/식품위생법 표시, 11/30 A사 라벨 확인):
  • 제품명 : …  • 모델명 : …      (한 줄에 항목이 여러 개)
  • 재질 : 304 스테인레스, 강화유리
  • 제조자 : …   • 제조국 : …
  • 수입/판매원 : …   • 고객센터(A/S) : …
항목 이름 표기(띄어쓰기·별칭)는 실제 라벨을 보고 늘린다 — 지금은 뼈대(LSY가 규칙 확인 중).
- KEEP: 쓰는 항목(이름 → 우리 칸). 제조자는 제조사 판단에 쓴다(담당자 요청 11/30: 수출자와 다를 수 있어 제조자 칸만).
- DROP: 화주 정보·화주를 알 수 있는 번호(수입판매자·고객센터·인증번호 등) → 값을 버린다. 화면·AI 어디에도 안 감.
"""

import re

from pydantic import BaseModel
from pydantic import Field as PField

from app.core.masking import all_names, mask_text

# 우리 칸 ← 라벨 항목 이름 후보(띄어쓰기 없앤 글자로 비교)
KEEP: dict[str, tuple[str, ...]] = {
    "product_name": ("제품명", "품명", "통명"),  # 통명: '품명' OCR 오타(12/09 B사 라벨)
    "kind": ("종류",),
    "model": ("모델명", "모델"),
    "material": ("재질", "소재", "재료"),
    "maker": (
        "제조자",
        "제조사",
        "제조원",
        "제조업자",
        "제조회사",
    ),  # 제조회사: 11/30 A사 라벨 확인
    "origin": ("제조국", "원산지"),
}
DROP: tuple[str, ...] = (
    "수입판매자",
    "수입판매원",
    "수입/판매원",
    "수입/판매자",
    "수입원",
    "판매원",
    "판매자",
    "상호",
    "고객센터",
    "고객상담",
    "A/S",
    "전화",
    "연락처",
    "주소",
    "안전인증번호",
    "안전확인번호",
    "인증번호",
    "전자파적합등록번호",
    "전자파식별부호",
    "적합성평가",
)
IGNORE: tuple[str, ...] = (  # 아는 항목이지만 쓰지 않음(모르는 항목으로 세지 않음)
    "정격전압",
    "포장재질",
    "주파수",
    "정격소비전력",
    "소비전력",
    "정격전류",
    "최대취반용량",
    "용량",
    "제조년월",
    "제조연월",
    "반품및교환",
    "반품",
    "교환",
    "사용상주의사항",
    "주의사항",
)
TITLE_WIN = 1000  # 제목이 보이면 더하는 점수(항목 수보다 늘 크게)
TITLE_WORDS = (  # 라벨 사진인지 알아보는 글자(띄어쓰기 없앤 글자로 비교) — 11/30 A사 라벨 제목 확인
    "한글표시사항",
    "한글표시",
    "안전관리법",
    "식품위생법",
    "표시광고법",  # '식품표시광고법에 의한 한글 표시사항'
    "에의한표시",  # '…안전 관리법/식품 위생법에 의한 표시'
)

_SEP = re.compile(r"[•·▪■●◆※*]")
COLON = re.compile(
    r"\s*[:：;]\s*|\s+\.\s+"
)  # OCR이 콜론을 ;·：·" . "로 읽기도 한다(11/30 예시 시험)


def _key(text: str) -> str:
    return re.sub(r"\s+", "", text)


def _near(a: str, b: str) -> bool:
    """글자 수가 같고 한 글자만 다르면 같은 이름(OCR 오타: 정격전암 ≈ 정격전압). 3글자 이상만."""
    return len(a) == len(b) >= 3 and sum(x != y for x, y in zip(a, b, strict=True)) <= 1


def _all_names() -> list[str]:
    names = [n for ns in KEEP.values() for n in ns] + list(DROP) + list(IGNORE)
    return sorted({_key(n) for n in names}, key=len, reverse=True)


def _is_name(text: str) -> bool:
    """아는 항목 이름인지(괄호 꼬리 '(A/S)'는 떼고, 한 글자 오타 허용)."""
    k = re.sub(r"\([^)]*\)$", "", _key(text))
    return bool(k) and any(k == n or _near(k, n) for n in _all_names())


def _cut_at_names(piece: str) -> list[str]:
    """'•'를 못 읽어 항목이 붙은 줄: '제품명 : A 모델명 : B' → ['제품명 : A', '모델명 : B'].
    낱말(또는 두 낱말) 바로 뒤에 콜론이 오고 그 낱말이 아는 항목 이름일 때만 그 자리에서 자른다."""
    tokens = list(re.finditer(r"\S+", piece))
    cuts = [0]
    for i in range(len(tokens)):
        if i == 0:
            continue
        for span in (1, 2):  # '반품 및 교환'처럼 이름이 띄어 쓰인 경우 두 낱말까지
            j = i + span - 1
            if j >= len(tokens):
                break
            text = piece[tokens[i].start() : tokens[j].end()]
            after = piece[tokens[j].end() :].lstrip()
            bare = COLON.split(text)[0]  # '모델명:'처럼 콜론이 붙은 낱말
            if (COLON.search(text) and _is_name(bare)) or (
                after[:1] in ":：;" and after and _is_name(text)
            ):
                cuts.append(tokens[i].start())
                break
    cuts = sorted(set(cuts))
    ends = [*cuts[1:], len(piece)]
    return [piece[a:b].strip() for a, b in zip(cuts, ends, strict=True) if piece[a:b].strip()]


def _name_value(piece: str) -> tuple[str, str]:
    """조각 1개 → (이름, 값). 콜론이 있으면 거기서, 없으면 앞 낱말(1~2개)이 아는 이름일 때 그 뒤를 값으로
    ('제조자 Zhongshan …'처럼 OCR이 콜론을 못 읽은 경우). 이름이 없으면 ('', 조각)."""
    m = COLON.search(piece)
    if m and piece[: m.start()].strip():
        return piece[: m.start()].strip(), piece[m.end() :].lstrip(" .:：;").strip()
    words = piece.split()
    for n in (2, 1):
        if len(words) >= n and _is_name(" ".join(words[:n])):
            return " ".join(words[:n]), " ".join(words[n:]).lstrip(" .:：;").strip()
    return "", piece


def split_items(line: str) -> list[tuple[str, str]]:
    """한 줄 → [(이름, 값)]. OCR이 콜론을 '•'·'.'로 읽거나 아예 빼도 읽는다(11/30 예시 파일 시험 결과):
    '• 제품명 •. 전기주전자' → ('제품명','전기주전자'), '• 제조국 • 중국' → ('제조국','중국'),
    '• 제조자 Zhongshan …' → ('제조자','Zhongshan …'). 이름을 못 찾은 조각은 버린다."""
    out: list[tuple[str, str]] = []
    pending = ""  # 값 없이 이름만 있던 조각 → 다음 조각이 값
    for part in _SEP.split(line):
        part = part.lstrip(" .:：;").strip()
        if not part:
            continue
        for piece in _cut_at_names(part):
            name, value = _name_value(piece)
            if pending and not name:
                out.append((pending, value))
                pending = ""
                continue
            pending = ""  # 값 없이 끝난 이름(예: '사용상 주의사항' 제목)은 버린다
            if name and not value:
                pending = name
            elif name:
                out.append((name, value))
    return out


def _match(name: str) -> str | None:
    """'DROP' · 우리 칸 이름 · 'IGNORE' · None(모름).
    먼저 정확히 같은(또는 그 이름으로 시작하는) 이름을 찾고, 없을 때만 한 글자 OCR 오타를 허용한다
    (제조국 ↔ 제조자처럼 한 글자 차이인 다른 항목을 잘못 잡지 않게)."""
    k = _key(name)
    table: list[tuple[str, str]] = [("DROP", d) for d in DROP]
    table += [(field, n) for field, names in KEEP.items() for n in names]
    table += [("IGNORE", n) for n in IGNORE]
    for target, n in table:
        nk = _key(n)
        if k == nk or k.startswith(nk) or (target == "DROP" and nk in k):
            return target
    for target, n in table:
        if _near(k, _key(n)):
            return target
    return None


class LabelFields(BaseModel):
    product_name: str = ""
    kind: str = ""
    model: str = ""
    material: str = ""
    maker: str = ""
    origin: str = ""
    model_confirmed: bool = (
        False  # 라벨 글자 안에서 신고 모델 코드를 찾았는지(이 라벨이 그 모델 것인지)
    )
    dropped: int = 0  # 버린 화주 정보 항목 수(값은 남기지 않음)
    unknown_items: list[str] = PField(
        default_factory=list
    )  # 모르는 항목 '이름'만(값 없음) — 규칙 늘릴 때 참고


def label_score(lines: list[str]) -> int:
    """라벨 사진일수록 큰 수: 제목 글자 + 아는 항목 이름 수."""
    joined = _key("".join(lines))
    # 제목('식품표시광고법에 의한 한글표시사항' 등)이 보이는 사진이 무조건 이긴다 — 글자가 아주 많은 다른 사진이
    # 항목 이름 점수로 라벨을 이기던 문제(12/08 LSY, B사 주방용품 엑셀)
    score = TITLE_WIN if any(w in joined for w in TITLE_WORDS) else 0
    for line in lines:
        score += sum(1 for name, _ in split_items(line) if _match(name) not in (None, "IGNORE"))
    return score


def _squash(text: str) -> str:
    return re.sub(r"[^0-9A-Z]", "", text.upper())


def parse_fields(
    lines: list[str], names: list[str] | None = None, expect_model: str = ""
) -> LabelFields:
    """글자 줄 → 항목. 남기는 값도 화주명 목록으로 한 번 더 가린다(목록이 없으면 그대로).
    expect_model: 이 라벨이 속한 모델(모델 폴더 이름). 'MMP-800MD'처럼 라벨 글자 어딘가에 있으면 모델명으로 확인
    — 항목 이름은 OCR이 크게 틀리기도 해서('모델명' → '오일영', 11/30) 아는 모델 코드를 찾는 편이 확실하다."""
    mask = names if names is not None else all_names()
    out = LabelFields()
    for line in lines:
        for name, value in split_items(line):
            field = _match(name)
            if field == "DROP":
                out.dropped += 1
                continue
            if field == "IGNORE":
                continue
            if field is None:
                if name not in out.unknown_items:
                    out.unknown_items.append(name)
                continue
            if not getattr(out, field) and value:
                setattr(out, field, mask_text(value, mask) if mask else value)
    if expect_model and _squash(expect_model):
        found = _squash(expect_model) in _squash(" ".join(lines))
        if found:
            out.model = expect_model
            out.model_confirmed = True
    return out


def from_title(lines: list[str]) -> list[str]:
    """제목 줄이 있으면 그 줄부터만(라벨을 필두로 관련 내용, 12/08 LSY). 없으면 그대로."""
    for i, line in enumerate(lines):
        if any(w in _key(line) for w in TITLE_WORDS):
            return lines[i:]
    return lines
