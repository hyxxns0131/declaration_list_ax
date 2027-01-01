"""LLM으로 보내기 전에 화주명을 [화주]로 가린다 (AGENTS 7장 2번). 담당: KHS

가릴 이름 목록은 코드에 쓰지 않는다. 화주 설정(rules/shippers/*.json)의 `mask_names`나
호출하는 쪽이 넘긴 목록을 쓴다. 돌려받은 값에 화주명을 다시 채우지 않는다.
"""

import re

MASK = "[화주]"


SHORT = 5  # 이 글자 수 이하 이름(약칭)은 낱말 전체가 같을 때만 가린다 — 다른 낱말 속 글자까지 가리지 않게


def mask_text(text: str, names: list[str]) -> str:
    for name in sorted({n.strip() for n in names if n.strip()}, key=len, reverse=True):
        pat = re.escape(name)
        if len(name) <= SHORT:
            pat = rf"(?<![0-9A-Za-z가-힣]){pat}(?![0-9A-Za-z가-힣])"
        text = re.sub(pat, MASK, text, flags=re.IGNORECASE)
    return text


def mask_inputs(value: object, names: list[str]) -> object:
    """dict·list·str 안의 글자를 모두 가린다."""
    if isinstance(value, str):
        return mask_text(value, names)
    if isinstance(value, list):
        return [mask_inputs(v, names) for v in value]
    if isinstance(value, dict):
        return {k: mask_inputs(v, names) for k, v in value.items()}
    return value


# ── 실제 화주명 목록: PC 전용 파일에서만 읽는다(임시 안전 조치 11/26, HS 결정 전) ─────────────
# 위치: DATA_DIR/mask_names.json (data/는 .gitignore). rules/shippers/*.json 등 커밋되는 파일에는 두지 않는다(공개 저장소).
# 형식: {"A": ["A기업", "A기업 영문 표기"], "B": ["B기업"]}  — 화주 id → 서류에 적히는 이름들(영문·약칭 포함)
#       배열만 두면 모든 화주 공통 목록으로 본다.
MASK_FILE = "mask_names.json"
# 화면에서 새로 등록한 화주(AI 화주 설정, HS 12/12)의 입력 화주명. AI로 보낼 때만 가리고 화면에서는 가리지 않는다
# (새 화주는 입력한 화주명이 곧 화면 이름이라, 화면에서 가리면 목록에 '[화주]'로 보인다). 형식은 MASK_FILE과 같다.
ADDED_FILE = "mask_names_added.json"


def mask_file():  # -> Path (config를 늦게 불러 순환 import를 피한다)
    from app.core.config import get_settings

    return get_settings().data_path / MASK_FILE


def added_file():  # -> Path
    return mask_file().with_name(ADDED_FILE)


def load_names() -> dict[str, list[str]]:
    """{화주 id: [이름]}. 파일이 없거나 형식이 틀리면 빈 dict(→ AI로 보내지 않는다)."""
    return _read_names(mask_file())


def load_added() -> dict[str, list[str]]:
    """새로 등록한 화주의 입력 화주명(AI 전송 때만 가림)."""
    return _read_names(added_file())


def _read_names(path) -> dict[str, list[str]]:
    import json

    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(raw, list):
        raw = {"*": raw}
    if not isinstance(raw, dict):
        return {}
    return {
        str(k): [str(n).strip() for n in v if str(n).strip()]
        for k, v in raw.items()
        if isinstance(v, list)
    }


def base_names() -> list[str]:
    """PC 전용 목록(mask_names.json)의 이름만. 목록이 '있는지'(AI 전송 허용·DB에서 만들기)는 이것으로 본다."""
    return sorted({n for names in load_names().values() for n in names}, key=len, reverse=True)


def standalone() -> bool:
    """Supabase 없이 쓰는 PC(이관용 exe)인지: 주소나 읽기 키가 비어 있다. 이때만 화면에서 등록한 화주명을 목록으로 쓴다."""
    from app.core.config import get_settings

    s = get_settings()
    return not (s.supabase_url and s.supabase_anon_key)


def registered_names() -> list[str]:
    """화면에서 등록해 지금 쓰는 화주의 화주명(DATA_DIR/shipper_registry.json, 읽기만)."""
    import json

    path = mask_file().with_name("shipper_registry.json")
    try:
        items = json.loads(path.read_text(encoding="utf-8"))["shippers"].values()
    except (OSError, ValueError, KeyError, AttributeError):
        return []
    names = {str(e.get("shipper_name") or "").strip() for e in items if e.get("status") == "active"}
    return sorted(names - {""}, key=len, reverse=True)


def all_names() -> list[str]:
    """모든 화주의 이름(한 서류에 다른 화주 이름이 섞여도 가리도록 전부 쓴다). 새로 등록한 화주 이름 포함.
    기본 목록이 없으면 빈 목록(새 화주 이름만으로는 AI 전송을 허용하지 않는다).
    Supabase 없이 쓰는 PC에서는 기본 목록을 만들 곳이 없으므로 화면에서 등록한 화주명을 기본 목록으로 쓴다."""
    base = base_names() or (registered_names() if standalone() else [])
    if not base:
        return []
    added = {n for names in load_added().values() for n in names}
    return sorted(set(base) | added, key=len, reverse=True)


# ── 화면으로 나가는 API 응답에서 화주 정보 가리기 (팀 규칙, HS 요청 11/30) ─────────────────────
# 화주명(mask_names.json) + 화주를 알 수 있는 연락처(전화·팩스·이메일)·사업자등록번호를 [화주]로 바꾼다.
# 가명 표기(A기업·B사 등)는 그대로 둔다. 서버 안의 원래 값(추출값·final_value)은 바꾸지 않고 응답만 바꾼다.
# 주소는 이름처럼 목록이 없어 글자로는 못 찾는다 → 화주 주소가 화면 값으로 나오는 칸은 없게 둔다(제조사 주소는 화주 아님).
PSEUDONYM = re.compile(r"^[A-Z]\s?(사|기업)(\s*\(.*\))?$")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# 'TEL: …', '팩스 …' 처럼 말머리가 붙은 번호
_PHONE_TAG = re.compile(
    r"(?i)(?<![0-9A-Za-z])(?:tel|fax|phone|mobile|전화(?:번호)?|팩스|휴대폰)\s*(?:no\.?)?\s*[:：.]?\s*"
    r"\+?\(?\d[\d()\-\s.]{6,}\d"
)
# 말머리 없는 번호: 국가번호(+82 …) 또는 국내 형식(02-123-4567, 010-1234-5678)
_PHONE = re.compile(
    r"(?<![\w\-])(?:\+\d{1,3}[\s\-]?\(?\d{1,4}\)?[\s\-]?\d{3,4}[\s\-]?\d{4}"
    r"|0\d{1,2}-\d{3,4}-\d{4})(?![\w\-])"
)
_BIZ_NO = re.compile(r"(?<![\w\-])\d{3}-\d{2}-\d{5}(?![\w\-])")  # 사업자등록번호
_SCREEN_RE: dict[tuple[str, ...], re.Pattern[str] | None] = {}


def screen_names() -> list[str]:
    """화면에서 가릴 화주 이름(가명 표기는 뺀다)."""
    return [
        n for n in base_names() if not PSEUDONYM.match(n)
    ]  # 새 화주 입력 이름은 화면에서 가리지 않는다


def _names_re(names: list[str]) -> re.Pattern[str] | None:
    key = tuple(names)
    if key not in _SCREEN_RE:
        parts = []
        for n in sorted({n.strip() for n in names if n.strip()}, key=len, reverse=True):
            p = re.escape(n)
            if len(n) <= SHORT:
                p = rf"(?<![0-9A-Za-z가-힣]){p}(?![0-9A-Za-z가-힣])"
            parts.append(p)
        _SCREEN_RE[key] = re.compile("|".join(parts), re.IGNORECASE) if parts else None
    return _SCREEN_RE[key]


def contact_spans(text: str) -> list[tuple[int, int]]:
    """연락처·사업자등록번호가 있는 글자 범위(원본 보기에서 검은 칸으로 덮을 때도 쓴다)."""
    spans = []
    for rx in (_EMAIL, _PHONE_TAG, _PHONE, _BIZ_NO):
        spans += [m.span() for m in rx.finditer(text)]
    return spans


# 화면의 화주 표기는 'A사'·'B사'만(팀 규칙, HS 결정 11/30). DB·드라이브 폴더 이름 'A기업'도 화면에서는 'A사'.
_PSEUDO_GIUP = re.compile(r"(?<![0-9A-Za-z가-힣])([A-Z])\s?기업")


def mask_screen_text(text: str, names: list[str]) -> str:
    rx = _names_re(names)
    if rx is not None:
        text = rx.sub(MASK, text)
    for pat in (_EMAIL, _PHONE_TAG, _PHONE, _BIZ_NO):
        text = pat.sub(MASK, text)
    return _PSEUDO_GIUP.sub(r"\1사", text)


def mask_screen(value: object, names: list[str] | None = None) -> object:
    """API 응답(dict·list·str) 안의 글자 값을 모두 가린다. 키는 그대로."""
    if names is None:
        names = screen_names()
    if isinstance(value, str):
        return mask_screen_text(value, names) if value else value
    if isinstance(value, list):
        return [mask_screen(v, names) for v in value]
    if isinstance(value, dict):
        return {k: mask_screen(v, names) for k, v in value.items()}
    return value
