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
    "product_name": ("제품명", "품명"),
    "kind": ("종류",),
    "model": ("모델명", "모델"),
    "material": ("재질", "소재", "재료"),
    "maker": ("제조자", "제조사", "제조원", "제조업자"),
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
TITLE_WORDS = (
    "한글표시사항",
    "한글표시",
    "안전관리법",
    "식품위생법",
)  # 라벨 사진인지 알아보는 글자

_SEP = re.compile(r"[•·▪■●◆※]")


def _key(text: str) -> str:
    return re.sub(r"\s+", "", text)


def split_items(line: str) -> list[tuple[str, str]]:
    """'• 제품명 : A • 모델명 : B' → [('제품명','A'), ('모델명','B')]. 콜론 없는 조각은 버림."""
    out: list[tuple[str, str]] = []
    for piece in _SEP.split(line):
        if ":" not in piece and "：" not in piece:
            continue
        name, _, value = piece.replace("：", ":").partition(":")
        if name.strip():
            out.append((name.strip(), value.strip()))
    return out


def _match(name: str) -> str | None:
    k = _key(name)
    for d in DROP:
        if _key(d) in k:
            return "DROP"
    for field, names in KEEP.items():
        if any(k == _key(n) or k.startswith(_key(n)) for n in names):
            return field
    return None


class LabelFields(BaseModel):
    product_name: str = ""
    kind: str = ""
    model: str = ""
    material: str = ""
    maker: str = ""
    origin: str = ""
    dropped: int = 0  # 버린 화주 정보 항목 수(값은 남기지 않음)
    unknown_items: list[str] = PField(
        default_factory=list
    )  # 모르는 항목 '이름'만(값 없음) — 규칙 늘릴 때 참고


def label_score(lines: list[str]) -> int:
    """라벨 사진일수록 큰 수: 제목 글자 + 아는 항목 이름 수."""
    joined = _key("".join(lines))
    score = sum(3 for w in TITLE_WORDS if w in joined)
    for line in lines:
        score += sum(1 for name, _ in split_items(line) if _match(name))
    return score


def parse_fields(lines: list[str], names: list[str] | None = None) -> LabelFields:
    """글자 줄 → 항목. 남기는 값도 화주명 목록으로 한 번 더 가린다(목록이 없으면 그대로)."""
    mask = names if names is not None else all_names()
    out = LabelFields()
    for line in lines:
        for name, value in split_items(line):
            field = _match(name)
            if field == "DROP":
                out.dropped += 1
                continue
            if field is None:
                if name not in out.unknown_items:
                    out.unknown_items.append(name)
                continue
            if not getattr(out, field):
                setattr(out, field, mask_text(value, mask) if mask else value)
    return out
