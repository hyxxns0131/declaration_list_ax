"""새 화주 첫 선적서류 → AI 설정 추천 + 필수 질문 (HS 12/12, 설계 docs/notes/KHS/first_questions_logic_1212.md). 담당: KHS
제안서 4번 기업 설정(규칙 표준화)·1번 검역 리스트. [신규] AI 설정 추천·필수 질문 / [재사용] 판독(a0)·드라이브 사본(drive_folders).

- AI가 먼저 서류를 최대한 읽어 화주 설정 칸을 채운다(확신 높음 + 코드 검사 통과 = 화면 초록 'AI 추천').
  그래도 꼭 필요한데 모르는 것만 질문 카드(rules/first_questions.json)로 묻는다.
- AI 값은 화주 설정 파일에 쓰지 않는다(AGENTS 0-5 ai_value/final_value). 담당자가 화면에서 확인하고 [저장]해야 들어간다.
- AI는 OpenAI만, core/llm.py call_structured 한 곳으로(AGENTS 7장). 입력한 화주명을 가릴 목록에 넣고 가린 뒤에만 보낸다.
  LLM_ENABLED=false·가릴 목록 없음이면 AI 없이 코드가 센 사실(받는 서류)만 추천하고 나머지는 질문으로.
- 결과는 DATA_DIR/first_setup/<화주 id>.json(PC 안)에만 둔다. 서류 원문은 넣지 않는다.
- 'AI로 화주 설정하기'로 시작한 화주만(ai_flow) 이 흐름을 탄다. 일반 [화주 추가] 화주는 파일이 없어 화면이 예전과 같다(HS 12/12).
- 순서(HS 12/12): 올린 서류 → 드라이브 '화주/선적서류/{B/L}' 저장 → 읽기만(검역 리스트 행은 아직 안 만듦, 규칙이 미설정이라)
  → AI 추천 → 담당자가 질문 답하고 [저장]해 규칙이 다 정해지면 first-import가 그 폴더를 기존 '드라이브에서 가져오기'로
  읽어 첫 선적 건을 만들고 '처리완료'로 옮긴다.
"""

import json
import logging
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel
from pydantic import Field as PField

from app.a4_settings.engine.service import RULES_DIR, unset_keys
from app.core.config import get_settings
from app.core.llm import call_structured
from app.core.schema.document import DocumentLine, ParsedDocument

log = logging.getLogger(__name__)

PROMPT, PROMPT_VERSION = "a4_settings/suggest_rules", 1
LINE_DOCS = (
    "CI",
    "PL",
)  # 품목 줄을 세는 서류(CI·PL 중 줄이 많은 쪽 하나 — 같은 품목을 두 번 세지 않게)
REQUIRED_DOC_TYPES = (
    "CI",
    "PL",
    "BL",
    "CO",
    "INTAKE_LIST",
)  # catalog required_docs 선택지 중 서류로 알 수 있는 것
MAX_LINES_TO_AI = 60  # AI로 보내는 품목 줄 수 상한(비용·전송량)
COLOR_SHARE = 0.5  # 색상 칸이 있는 줄이 이 비율 이상이어야 색상 규칙 추천을 받는다(설계 4-3)
HIGH, LOW = "high", "low"


# ── 설정 파일 ──────────────────────────────────────────────────────────────


def questions_conf(rules_dir: Path = RULES_DIR) -> dict:
    return json.loads((rules_dir / "first_questions.json").read_text(encoding="utf-8"))


def _catalog_rules(rules_dir: Path = RULES_DIR) -> dict[str, dict]:
    cat = json.loads((rules_dir / "catalog.json").read_text(encoding="utf-8"))
    return {r["key"]: r for g in cat["groups"] for r in g["rules"]}


def _store(shipper_id: str) -> Path:
    return get_settings().data_path / "first_setup" / f"{shipper_id}.json"


def load(shipper_id: str) -> dict | None:
    path = _store(shipper_id)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def save(shipper_id: str, data: dict) -> None:
    path = _store(shipper_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# ── 1. 서류에서 센 사실 ───────────────────────────────────────────────────────


def _line_doc_lines(docs: list[ParsedDocument]) -> tuple[str, list[DocumentLine]]:
    best = ("", [])
    for d in docs:
        if d.doc_type in LINE_DOCS and len(d.lines) > len(best[1]):
            best = (d.doc_type, list(d.lines))
    return best


def facts(docs: list[ParsedDocument], has_history: bool = False) -> dict:
    """코드가 센 사실(AI 추천을 검사하는 기준). 값·이름은 넣지 않고 개수와 종류만(모델 코드는 색상 여러 개인 것만)."""
    src, lines = _line_doc_lines(docs)
    colored = [ln for ln in lines if ln.color.strip() or ln.outer_color.strip()]
    colors_by_model: dict[str, set[str]] = defaultdict(set)
    for ln in colored:
        if ln.model.strip():
            colors_by_model[ln.model.strip()].add((ln.color or ln.outer_color).strip().upper())
    n = len(lines)
    return {
        "doc_types": sorted({d.doc_type for d in docs}),
        "line_source": src,
        "lines": n,
        "color_lines": len(colored),
        "outer_color_lines": sum(1 for ln in lines if ln.outer_color.strip()),
        "part_lines": sum(1 for ln in lines if ln.is_part),
        "multi_color_models": sorted(m for m, c in colors_by_model.items() if len(c) > 1),
        "has_color": n > 0 and len(colored) / n >= COLOR_SHARE,
        "has_parts": any(ln.is_part for ln in lines),
        "has_history": has_history,
    }


def _need_ok(need: str, f: dict) -> bool:
    if need == "docs":
        return bool(f.get("doc_types"))
    if need == "lines":
        return int(f.get("lines") or 0) > 0
    return bool(f.get(need))


# ── 2. 코드 추천(AI 없이도) ───────────────────────────────────────────────────


def code_suggestions(f: dict) -> dict[str, dict]:
    """받는 서류: 올린 서류 종류 그대로(설계 4-3, AI 불필요)."""
    got = [t for t in REQUIRED_DOC_TYPES if t in f.get("doc_types", [])]
    if not got:
        return {}
    label = ", ".join("B/L" if t == "BL" else t for t in got)
    return {
        "required_docs": {
            "value": got,
            "confidence": HIGH,
            "evidence": f"첫 선적서류에 들어 있던 서류: {label}",
            "source": "code",
        }
    }


# ── 3. AI 추천 ───────────────────────────────────────────────────────────────


class Suggestion(BaseModel):
    key: str
    value: Any = None
    confidence: str = LOW
    evidence: str = ""


class SuggestOut(BaseModel):
    suggestions: list[Suggestion] = PField(default_factory=list)
    unknown: list[str] = PField(default_factory=list)


def _doc_summary(d: ParsedDocument) -> dict:
    return {
        "doc_type": d.doc_type,
        "vessel": d.vessel,
        "manufacturer_name": d.manufacturer_name,
        "lines": [
            {
                "model": ln.model,
                "description": ln.description,
                "color": ln.color,
                "outer_color": ln.outer_color,
                "quantity": ln.quantity,
                "is_part": ln.is_part,
            }
            for ln in d.lines[:MAX_LINES_TO_AI]
        ],
    }


def ai_keys(conf: dict) -> dict[str, dict]:
    return {k: v for k, v in conf.get("ai_keys", {}).items() if not k.startswith("_")}


def suggest(
    docs: list[ParsedDocument], f: dict, mask_names: list[str], rules_dir: Path = RULES_DIR
) -> SuggestOut | None:
    """AI 추천(OpenAI, core/llm.py). 서류 요약 + 센 사실 + 추천해도 되는 규칙(키·이름·형식·선택지)만 보낸다.
    화주 설정 값(A사·B사)은 보내지 않는다. 못 부르면(꺼짐·가릴 목록 없음·실패) None."""
    keys = ai_keys(questions_conf(rules_dir))
    cat = _catalog_rules(rules_dir)
    rules = [
        {
            "key": k,
            "label": cat[k].get("label", k),
            "type": cat[k].get("type"),
            "options": [o.get("value") for o in cat[k].get("options", [])],
        }
        for k, v in keys.items()
        if k in cat and not v.get("code") and _need_ok(str(v.get("need", "")), f)
    ]
    if not rules or not docs:
        return None
    inputs = {
        "documents": [_doc_summary(d) for d in docs if d.doc_type in (*LINE_DOCS, "BL", "CO")],
        "facts": {k: v for k, v in f.items() if k != "has_history"},
        "rules": rules,
    }
    try:
        return call_structured(PROMPT, PROMPT_VERSION, inputs, SuggestOut, mask_names=mask_names)
    except Exception:  # AI 실패가 화주 등록을 막지 않게(질문 카드로 대신 묻는다)
        log.warning("suggest_rules failed", exc_info=True)
        return None


def _value_ok(rule: dict, value: Any) -> bool:
    t = rule.get("type")
    opts = [o.get("value") for o in rule.get("options", [])]
    if t == "bool":
        return isinstance(value, bool)
    if t == "select":
        return value in opts
    if t == "multi":
        return isinstance(value, list) and all(v in opts for v in value)
    if t == "text":
        return isinstance(value, str)
    if t == "int":
        return value is None or (
            isinstance(value, int) and not isinstance(value, bool) and value > 0
        )
    return False


def check(out: SuggestOut | None, f: dict, rules_dir: Path = RULES_DIR) -> dict[str, dict]:
    """AI 추천을 코드로 다시 본다(설계 4-3): 목록에 있는 키·형식에 맞는 값·서류 사실과 맞을 때만 받는다.
    근거 글이 없으면 버린다. 규칙별 최대 확신(max_confidence)을 넘지 않게 낮춘다."""
    if out is None:
        return {}
    keys = ai_keys(questions_conf(rules_dir))
    cat = _catalog_rules(rules_dir)
    got: dict[str, dict] = {}
    for s in out.suggestions:
        conf = keys.get(s.key)
        if not conf or conf.get("code") or s.key not in cat:
            continue
        if not _need_ok(str(conf.get("need", "")), f) or not s.evidence.strip():
            continue
        if not _value_ok(cat[s.key], s.value):
            continue
        level = HIGH if s.confidence.strip().lower() == HIGH else LOW
        if conf.get("max_confidence") == LOW:
            level = LOW
        got[s.key] = {
            "value": s.value,
            "confidence": level,
            "evidence": s.evidence.strip()[:200],
            "source": "ai",
        }
    return got


# ── 4. 첫 서류 처리 결과 보관 ─────────────────────────────────────────────────


def start(shipper_id: str) -> None:
    """'AI로 화주 설정하기' 시작 표시. 서류 읽기·드라이브 저장이 실패해도 이 화주는 AI 흐름(다시 올리기 칸)으로 남는다."""
    save(shipper_id, {**(load(shipper_id) or {}), "ai_flow": True, "reading": True, "error": ""})


def fail(shipper_id: str, message: str) -> None:
    """첫 서류 처리 실패: 읽는 중 표시를 끄고 이유를 남긴다(화면 다시 올리기 칸에 보임)."""
    save(shipper_id, {**(load(shipper_id) or {}), "reading": False, "error": message})


def set_importing(shipper_id: str, on: bool) -> None:
    """첫 선적 건을 검역 리스트로 가져오는 중 표시(검역 신고 리스트 화면이 보고 안내·자동 새로 읽기, 12/12 HS)."""
    data = load(shipper_id) or {}
    if data:
        save(shipper_id, {**data, "importing": on})


def mark_imported(shipper_id: str, result: dict) -> None:
    """첫 선적 건을 검역 리스트로 가져온 결과(건수·처리완료 이동 상태만)."""
    data = load(shipper_id) or {}
    save(shipper_id, {**data, "imported": result, "importing": False})


def run(
    shipper_id: str,
    docs: list[ParsedDocument],
    mask_names: list[str],
    has_history: bool = False,
    bl_no: str = "",
    drive_result: dict | None = None,
    rules_dir: Path = RULES_DIR,
    folder: str = "",
) -> dict:
    """사실 세기 → AI 추천 → 코드 검사 → 코드 추천을 합쳐 보관. 코드 추천(받는 서류)이 AI보다 우선."""
    f = facts(docs, has_history)
    out = suggest(docs, f, mask_names, rules_dir)
    rec = {**check(out, f, rules_dir), **code_suggestions(f)}
    data = {
        "ai_flow": True,
        "reading": False,
        "error": "",
        "folder": folder,  # 드라이브 '선적서류' 아래 폴더 이름(first-import가 찾는다)
        "imported": None,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "bl_no": bl_no,
        "facts": f,
        "ai_used": out is not None,
        "suggestions": rec,
        "drive": drive_result or {},
    }
    save(shipper_id, data)
    return data


# ── 5. 화면용: 초록 추천 + 질문 카드 ─────────────────────────────────────────


def _show(q: dict, f: dict) -> bool:
    cond = q.get("show_if")
    return not cond or _need_ok(str(cond), f)


def first_setup(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """GET first-setup. ai = 아직 고르지 않은 규칙 중 확신 높은 추천(화면 초록) · questions = 꼭 필요한데
    아직 안 골랐고 초록 추천도 없는 것 · hidden = 서류 사실로 묻지 않는 것(이유). 첫 서류가 없으면 질문만.
    common(HS 12/12 "서류를 먼저 줬는데 왜 설정할 게 많아"): 첫 서류로 시작한 화주는 AI 추천도 질문도 아닌 나머지
    미설정 규칙을 공통 값(rules/default.json)으로 미리 채운다(화면 회색 '공통 기본값', 바꿀 수 있음, [저장] 전까지 파일에 없음).
    → AI 흐름에서는 빈칸이 남지 않고, 사람이 답할 것은 질문 카드뿐이다."""
    stored = load(shipper_id) or {}
    if not stored.get("ai_flow"):
        # 일반 [화주 추가] 화주: AI 흐름 없음 → 화면은 예전 그대로(질문·초록·회색 없음)
        return {"ai_flow": False, "has_docs": False, "common": {}, "bl_no": "", "ai_used": False,
                "ai": {}, "questions": [], "hidden": [], "facts": {}, "imported": None}  # fmt: skip
    has_docs = (
        "facts" in stored
    )  # 시작만 하고 서류 읽기가 실패했으면 False → 화면은 다시 올리기 칸만
    if not has_docs or stored.get("reading"):
        # 읽는 중(reading: 화면은 기다리며 다시 묻는다) 또는 실패(error: 다시 올리기 칸에 이유)
        return {"ai_flow": True, "has_docs": False, "reading": bool(stored.get("reading")),
                "error": str(stored.get("error") or ""), "common": {}, "bl_no": "", "ai_used": False,
                "ai": {}, "questions": [], "hidden": [], "facts": {}, "imported": None}  # fmt: skip
    f = stored.get("facts") or {}
    rec: dict[str, dict] = stored.get("suggestions") or {}
    pending = set(unset_keys(shipper_id))
    green = {k: v for k, v in rec.items() if v.get("confidence") == HIGH and k in pending}
    questions, hidden = [], []
    for q in questions_conf(rules_dir).get("questions", []):
        keys = [str(k) for k in q.get("keys", [])]
        if not any(k in pending for k in keys) or all(k in green for k in keys):
            continue  # 이미 골랐거나 AI가 확신 있게 채움
        if not _show(q, f):
            hidden.append({"id": q["id"], "text": q["text"], "why": q.get("hidden_why", "")})
            continue
        guess = next((rec[k] for k in keys if k in rec and k not in green), None)
        questions.append(
            {
                "id": q["id"],
                "text": q["text"],
                "why": q.get("why", ""),
                "keys": keys,
                "choices": q.get("choices", []),
                "guess": guess,
            }
        )
    common: dict[str, dict] = {}
    # AI 흐름 화주는 빈칸이 남지 않게: AI 추천도 질문도 아닌 미설정 규칙 = 공통 값
    asked = {k for q in questions for k in q["keys"]}
    why_hidden = {
        k: h_why
        for q in questions_conf(rules_dir).get("questions", [])
        for k in q.get("keys", [])
        for h_why in [q.get("hidden_why", "")]
        if q["id"] in {h["id"] for h in hidden}
    }
    base = json.loads((rules_dir / "default.json").read_text(encoding="utf-8"))
    for k in sorted(pending - set(green) - asked):
        if k not in base:
            continue
        reason = (
            f"{why_hidden[k]} → 공통 값"
            if why_hidden.get(k)
            else "공통 값(화주마다 다를 근거 없음)"
        )
        common[k] = {"value": base[k], "evidence": reason, "source": "common"}
    return {
        "ai_flow": True,
        "reading": False,
        "error": "",
        "importing": bool(stored.get("importing")),
        "imported": stored.get("imported"),
        "has_docs": True,
        "common": common,
        "bl_no": stored.get("bl_no", ""),
        "ai_used": bool(stored.get("ai_used")),
        "ai": green,
        "questions": questions,
        "hidden": hidden,
        "facts": {k: f.get(k) for k in ("doc_types", "lines", "color_lines", "part_lines")}
        if f
        else {},
    }
