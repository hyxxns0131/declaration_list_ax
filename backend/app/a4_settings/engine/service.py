"""화주 설정 → A1·A3에 주입: get_rules(shipper_id). 담당: JUJ [신규] A4-2

3단으로 합친다(팀 협의 11/30: 저장소 파일은 기본값으로 읽기만, 화면 저장 값은 DATA_DIR):
  rules/default.json(공통 기본값) → rules/shippers/<id>.json(기본 화주 A·B) → DATA_DIR/shipper_settings.json(화면 저장 값)
등록 안 된 화주는 공통 기본값으로 시작한다(RULES 11-9 '새 화주 기본값').
코드에 화주 이름을 쓰지 않는다(AGENTS 원칙 2).

미설정(12/08 요청): 화면에서 새로 등록한 화주는 모든 업무 규칙이 '미설정'으로 시작한다(설정 항목 unset 목록).
- 미설정 = 아직 고르지 않음. 사용자가 고른 '사용 안 함'(false·빈 목록·null 선택지)과 다르다. 값이 아니라 목록으로 구분한다.
- 처리 코드가 부르는 get_rules는 미설정 항목이 하나라도 있으면 공통 기본값으로 채우지 않고 SettingsIncomplete(409)를
  던진다 → 그 처리는 진행하지 않고 "화주설정에서 ○○을 먼저 정해 주세요"로 안내된다.
- 화면 조회·저장(shippers/service.py)은 view_rules로 읽는다: 미설정 항목은 None으로 보인다(기본값으로 다시 채우지 않음).
- 기존 화주(A·B, 미설정 목록이 없는 등록 화주)는 바뀌지 않는다.
"""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from app.a4_settings.shippers import overrides
from app.core.config import REPO_ROOT
from app.core.errors import AppError
from app.core.schema.history import C_NAME_EN, C_NAME_KO, C_RECORD
from app.core.schema.shipper import ShipperSettings

if TYPE_CHECKING:
    from app.a4_settings.versions.rules_at import RulesAt

RULES_DIR = REPO_ROOT / "backend" / "rules"

# 화면 저장 값(values)으로 덮어쓰지 않는 키: id·이름은 저장소/등록 정보,
# mask_names는 DATA_DIR/mask_names.json만 쓴다(core/masking.py).
# 신고 묶음 조건(group_by_vessel·group_by_maker 포함)은 모두 끌 수 있다(HS 요청 12/07 — 이전 '끌 수 없음'을 대체)
NOT_OVERRIDABLE = frozenset({"shipper_id", "display_name", "mask_names"})


def _load(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def _safe(shipper_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", shipper_id)


def base_layer(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """저장소 화주 파일 + (화면에서 추가한 화주면) id·이름. 화면 저장 값은 뺀다.
    save_shipper가 '기본과 다른 키'만 저장할 때 기준으로 쓴다(기본 = default.json + 이 값)."""
    safe = _safe(shipper_id)
    if not safe:
        return {}
    layer = _load(rules_dir / "shippers" / f"{safe}.json")
    e = overrides.entry(safe)
    if e and e.get("created"):
        layer = {"shipper_id": safe, "display_name": e.get("display_name", safe), **layer}
    return layer


def saved_values(shipper_id: str) -> dict:
    """화면에서 저장한 값(덮어쓸 수 없는 키는 뺀다)."""
    safe = _safe(shipper_id)
    e = overrides.entry(safe) if safe else None
    values = (e or {}).get("values") or {}
    return {k: v for k, v in values.items() if k not in NOT_OVERRIDABLE}


def merge_rules(default: dict, shipper: dict, shipper_id: str) -> ShipperSettings:
    """순수 함수: 기본값 + 화주 값 → ShipperSettings. 신고 묶음 조건도 화주 값 그대로(12/07부터 끌 수 있음)."""
    data = {**default, **shipper}
    data["shipper_id"] = shipper.get("shipper_id", shipper_id)
    data["display_name"] = shipper.get("display_name", shipper_id)
    if "record_spec_match" in data:  # 이전 형식(null·'any') → inherit·ignore
        data["record_spec_match"] = normalize_record_spec_match(data["record_spec_match"])
    return ShipperSettings.model_validate(data)


UNSET = "unset"  # DATA_DIR 설정 항목: 아직 고르지 않은 규칙 키 목록(새로 등록한 화주만)


class SettingsIncomplete(AppError):
    """미설정 규칙이 있어 처리를 진행하지 않음. keys = 미설정 규칙 키(화면 이름은 message에)."""

    def __init__(self, shipper_id: str, keys: list[str], labels: list[str]) -> None:
        shown = ", ".join(labels[:6]) + (f" 외 {len(labels) - 6}개" if len(labels) > 6 else "")
        super().__init__(
            "settings_incomplete",
            f"화주설정에서 아직 정하지 않은 항목이 있어 이 처리를 진행하지 않았습니다. "
            f"화주설정에서 먼저 정해 주세요: {shown}",
            409,
        )
        self.shipper_id = shipper_id
        self.keys = keys


def never_unset_keys(rules_dir: Path = RULES_DIR) -> set[str]:
    """catalog never_unset=true 규칙 키: 새 화주도 미설정으로 두지 않고 기본값(확정 상태)으로 시작한다.
    예: split_row_by_spec_class(기본 false, 팀원 결정 12/10). 다른 규칙은 미설정 정책(12/08) 그대로."""
    cat = _load(rules_dir / "catalog.json")
    return {
        r["key"] for g in cat.get("groups", []) for r in g.get("rules", []) if r.get("never_unset")
    }


def unset_keys(shipper_id: str) -> list[str]:
    """아직 고르지 않은 규칙 키(정렬). 기존 화주·모두 고른 화주는 빈 목록.
    never_unset 키는 저장된 목록에 남아 있어도 빼고 본다(그 키만 기본값·저장값으로 정리, 12/10)."""
    safe = _safe(shipper_id)
    e = overrides.entry(safe) if safe else None
    return sorted({str(k) for k in ((e or {}).get(UNSET) or [])} - never_unset_keys())


def rule_labels(keys: list[str], rules_dir: Path = RULES_DIR) -> list[str]:
    """규칙 키 → 화면 이름(catalog 순서)."""
    cat = _load(rules_dir / "catalog.json")
    want = set(keys)
    labels = [r["label"] for g in cat.get("groups", []) for r in g.get("rules", []) if r["key"] in want]
    known = {r["key"] for g in cat.get("groups", []) for r in g.get("rules", [])}
    return labels + sorted(k for k in want if k not in known)


def merged_rules(shipper_id: str, rules_dir: Path = RULES_DIR) -> ShipperSettings:
    """3단 합치기 결과(미설정 검사 없음). 이름 표시 등 규칙 값을 쓰지 않는 곳과 화면 조회(view_rules)만 쓴다."""
    default = _load(rules_dir / "default.json")
    shipper = {**base_layer(shipper_id, rules_dir), **saved_values(shipper_id)}
    return merge_rules(default, shipper, shipper_id)


def blank_unset(settings: ShipperSettings, unset: list[str] | set[str]) -> ShipperSettings:
    """미설정 키를 None으로 바꾼 사본(검증 없이). 화면 조회·규칙 버전 비교용 — 처리 코드에 주지 않는다."""
    return settings.model_copy(update={k: None for k in unset}) if unset else settings


def view_rules(shipper_id: str, rules_dir: Path = RULES_DIR) -> ShipperSettings:
    """화면용: 합친 규칙에서 미설정 항목은 None(공통 기본값으로 채우지 않음)."""
    return blank_unset(merged_rules(shipper_id, rules_dir), unset_keys(shipper_id))


def rules_for(shipper_id: str, keys: tuple[str, ...], rules_dir: Path = RULES_DIR) -> ShipperSettings:
    """설정 하나·몇 개만 읽는 공개 함수용: 그 키가 미설정일 때만 SettingsIncomplete(다른 미설정 키와 상관없음)."""
    missing = sorted(set(keys) & set(unset_keys(shipper_id)))
    if missing:
        raise SettingsIncomplete(shipper_id, missing, rule_labels(missing, rules_dir))
    return merged_rules(shipper_id, rules_dir)


def get_rules(shipper_id: str, rules_dir: Path = RULES_DIR) -> ShipperSettings:
    """A0·A1·A2·A3가 부르는 공개 함수. 모양(인자·반환)은 바꾸지 않는다.
    미설정 규칙이 있으면 공통 기본값을 대신 쓰지 않고 SettingsIncomplete(409, 정할 항목 안내)를 던진다(12/08)."""
    keys = unset_keys(shipper_id)
    if keys:
        raise SettingsIncomplete(shipper_id, keys, rule_labels(keys, rules_dir))
    return merged_rules(shipper_id, rules_dir)


def preview_rules(shipper_id: str, values: dict, rules_dir: Path = RULES_DIR) -> ShipperSettings:
    """저장하기 전 미리 보기: 화면 저장 값(values)을 지금 저장된 값 대신 넣었을 때의 규칙(get_rules와 같은 합치기).
    설정 저장이 '규칙이 실제로 바뀌는지' 판단할 때 쓴다(규칙 버전 기록, AGENTS 5-6)."""
    default = _load(rules_dir / "default.json")
    own = {k: v for k, v in values.items() if k not in NOT_OVERRIDABLE}
    return merge_rules(default, {**base_layer(shipper_id, rules_dir), **own}, shipper_id)


# ── 규칙 기간(이전 규칙 기간의 행은 새 규칙으로 다시 판단하지 않음, 규칙 버전 기준 확정 12/03) ──
# 규칙 기간 = 실제 규칙이 바뀐 설정 저장이 성공한 시각(설정 항목 rules_since, 시간대 포함)부터 다음 변경 전까지.
# 행의 기간 = 그 행을 만들 때의 rules_since(행 칸 rule_since — core/schema/history.py에 KHS가 추가해야 함, 요청 문서 참고).
#   칸이 아직 없거나 비어 있으면 None = '규칙 버전 기록 전부터 쓰던 기간'으로 본다(rules_since가 None인 기간과 같음).
# 다른 영역(a1_history·a3_judge)은 아래 공개 함수로만 판단한다: 행 단계에서 지금 기간이 아니면 건드리지 않는다.


def current_rules_since(shipper_id: str) -> str | None:
    """지금 규칙이 적용되기 시작한 시각(ISO, 시간대 포함). 규칙을 한 번도 바꾸지 않았으면 None."""
    safe = _safe(shipper_id)
    e = overrides.entry(safe) if safe else None
    return (e or {}).get("rules_since")


def row_rule_since(row: object) -> str | None:
    """행이 속한 규칙 기간의 시작 시각. 행 칸 rule_since가 없거나 비면 None(규칙 버전 기록 전 기간)."""
    v = getattr(row, "rule_since", None)
    return v if isinstance(v, str) and v else None


def in_current_period(shipper_id: str, row: object, current: str | None | object = ...) -> bool:
    """행이 지금 규칙 기간의 행인지. 아니면(이전 기간) 값·판단·신고건을 그대로 둬야 한다.
    current를 주면 그 값을 쓴다(여러 행을 볼 때 한 번만 읽기)."""
    now = current_rules_since(shipper_id) if current is ... else current
    return row_rule_since(row) == now


def split_by_period(shipper_id: str, rows: list) -> tuple[list, list]:
    """(지금 기간 행, 이전 기간 행). 순서는 그대로."""
    now = current_rules_since(shipper_id)
    cur = [r for r in rows if row_rule_since(r) == now]
    old = [r for r in rows if row_rule_since(r) != now]
    return cur, old


def period_key(row: object) -> str:
    """신고건 나누기 키에 넣을 규칙 기간 값(서로 다른 기간의 행이 한 신고건으로 묶이지 않게). 기록 전 기간은 ''."""
    return row_rule_since(row) or ""


def rules_at(shipper_id: str, since: str | None, user_token: str | None = None) -> "RulesAt":
    """규칙 기간 since(행·신고건의 rule_since)에 실제로 적용되던 규칙 전체(공개 함수, 12/04).

    지금 기간이면 지금 규칙, 과거 기간이면 보관된 당시 규칙. 못 찾으면 지금 규칙·기본 JSON으로 대신하지 않는다.
    반환 RulesAt: `.ok`면 `.rules`(ShipperSettings) 사용, 아니면 `.status`·`.message`로 '당시 규칙 확인 필요' 보류.
    상태·찾는 순서는 a4_settings/versions/rules_at.py 머리말.
    """
    from app.a4_settings.versions.rules_at import rules_at as _rules_at

    return _rules_at(shipper_id, since, user_token)


# 자료 폴더 검색 기준(JUJ 12/05): 근거 자료 폴더를 무엇으로 찾는지. 값 이름은 a3_judge/model_docs의 basis와 같다.
FOLDER_SEARCH_BASES = ("model", "record")


def folder_search_basis(shipper_id: str, rules_dir: Path = RULES_DIR) -> str | None:
    """공개(KHS·LSY 읽기용): 'model'(모델번호 폴더) | 'record'(실적번호 폴더) | None(설정 필요 — 새 화주 등).
    저장·검증은 a4_settings, 실제 폴더 검색 연결은 각 담당(docs/notes/JUJ/folder-search-basis.md).
    '실적 구분 기준'(사용 가능한 실적 비교 조건)과 다른 설정이다. 모르는 값은 None으로 돌려준다.
    미설정(12/08 새 화주)도 None = 설정 필요(검색하지 않음). 기본값으로 채우지 않는다."""
    if "folder_search_basis" in unset_keys(shipper_id):
        return None
    v = rule(merged_rules(shipper_id, rules_dir), "folder_search_basis")
    return v if v in FOLDER_SEARCH_BASES else None


# 표의 구분 칸(LSY 요청, JUJ 12/07): 검역이력·판단 수정 표 맨 앞에 보여줄 검역이력 칸 이름.
# 값은 core/schema/history.py 열 이름 그대로(모델명만 뽑은 값 같은 새 칸이 아니다). 고를 수 있는 값은 rules/catalog.json과 같게.
HISTORY_DIFF_COLUMNS = (C_NAME_KO, C_NAME_EN, C_RECORD)


def history_diff_column(shipper_id: str, rules_dir: Path = RULES_DIR) -> str | None:
    """공개(LSY 읽기용): 표의 구분 칸 = 검역이력 열 이름('한글 제품명(모델넘버)'·'영문 제품명'·'실적접수번호 (승인일)') | None.

    None = '기본값 사용'(설정 비움·모르는 값). 이때의 기존 방식은 **LSY가 표 쪽에서** 적용한다:
    folder_search_basis가 'model'이면 한글 제품명(모델넘버), 'record'면 영문 제품명.
    이 함수는 저장된 값만 돌려주고 기존 방식을 대신 계산하지 않는다(표 연결은 LSY FinalEditTable·groupDiff,
    docs/notes/JUJ/history-diff-column.md).
    미설정(12/08 새 화주)이면 '기본값 사용'으로 대신하지 않고 SettingsIncomplete(정할 항목 안내)."""
    v = rule(rules_for(shipper_id, ("history_diff_column",), rules_dir), "history_diff_column")
    return v if v in HISTORY_DIFF_COLUMNS else None


# ── 재질·실적: 재질 구분 설정 3개(JUJ 12/07, 판단 연결은 LSY) ─────────────────────────────
# ③ 실적 고를 때 재질 구분 비교. inherit = 기존 규칙(same_record_same_spec) 따름, same = 같은 구분 실적만, ignore = 안 봄.
# 이전 형식(null·'any', 12/07 초안)도 읽는다: null → inherit, 'any' → ignore.
RECORD_SPEC_MATCH_VALUES = ("inherit", "same", "ignore")
RECORD_SPEC_MATCH_LEGACY = {None: "inherit", "any": "ignore"}


def normalize_record_spec_match(value: object) -> object:
    """이전 형식 → 지금 형식. 모르는 값은 그대로 돌려줘 저장 검증에서 거절되게 한다."""
    if value is None or value == "any":
        return RECORD_SPEC_MATCH_LEGACY[value]
    return value


def record_spec_match_mode(settings: ShipperSettings) -> str:
    """공개(LSY): 'inherit' | 'same' | 'ignore'. 모르는 값이면 inherit(지금 동작 그대로)."""
    v = normalize_record_spec_match(rule(settings, "record_spec_match"))
    return v if v in RECORD_SPEC_MATCH_VALUES else "inherit"


def record_spec_match_of(settings: ShipperSettings) -> bool:
    """공개(LSY 실적 고르기용): 실적을 고를 때 재질 구분이 같은 실적만 쓸지(record_pick choose_record의 same_spec).

    same → True, ignore → False, inherit → 기존 규칙 same_record_same_spec 값(지금 동작 그대로).
    same_record_same_spec의 다른 동작(같은 실적을 쓴 이력 행의 재질 구분 따르기)은 이 값과 상관없다.
    근거: B기업실적 특이사항 '같은 재질도 규격 구분(깊이 2.5cm·용량 3L·가열조리용)마다 실적이 따로 있음' (JUJ 12/07)."""
    mode = record_spec_match_mode(settings)
    if mode != "inherit":
        return mode == "same"
    return bool(rule(settings, "same_record_same_spec", True))


def record_spec_match(shipper_id: str, rules_dir: Path = RULES_DIR) -> bool:
    """record_spec_match_of(get_rules(shipper_id)). 화주 id로 읽을 때.
    미설정이면(두 키 중 하나라도) SettingsIncomplete — inherit·기본값으로 대신 정하지 않는다(12/08)."""
    keys = ("record_spec_match", "same_record_same_spec")
    return record_spec_match_of(rules_for(shipper_id, keys, rules_dir))


def spec_from_test_limits_of(settings: ShipperSettings) -> bool:
    """공개(LSY): ② 다른 근거가 없을 때 성적서 납·카드뮴 기준 수치(단위)로 재질 구분을 짐작할지.
    켜면 짐작한 값은 '확인 필요'로 둔다. 기본 켬(지금 LSY 동작과 같음)."""
    return bool(rule(settings, "spec_from_test_limits", True))


SPEC_OVERRIDE_FIELDS = ("record_no", "model", "material", "spec")


def record_spec_overrides_of(settings: ShipperSettings) -> list[dict]:
    """공개(LSY): ① 실적별 재질 구분 고정 목록 [{record_no, model, material, spec}] (빈 칸은 '')."""
    raw = rule(settings, "record_spec_overrides", None)
    out: list[dict] = []
    for item in raw if isinstance(raw, list) else []:
        if isinstance(item, dict):
            out.append({k: str(item.get(k) or "").strip() for k in SPEC_OVERRIDE_FIELDS})
    return out


def _same_text(a: str, b: str) -> bool:
    return "".join(a.split()).casefold() == "".join(b.split()).casefold()


def spec_override_for(
    settings: ShipperSettings, record_no: str, model: str = "", material: str = ""
) -> dict | None:
    """공개(LSY): 이 실적(·모델·재질)에 고정한 재질 구분 한 줄. 없으면 None.

    실적접수번호는 꼭 같아야 하고, 줄에 적은 모델명·재질은 그것도 같아야 한다(비운 칸은 모두 해당).
    여러 줄이 맞으면 모델명·재질까지 적은(더 구체적인) 줄, 같으면 먼저 적은 줄. 돌려준 줄의 spec을 쓰고
    근거는 기업 설정(RULE, record_spec_overrides)으로 남긴다."""
    best: tuple[int, dict] | None = None
    for item in record_spec_overrides_of(settings):
        if (
            not item["record_no"]
            or not item["spec"]
            or not _same_text(item["record_no"], record_no or "")
        ):
            continue
        if item["model"] and not _same_text(item["model"], model or ""):
            continue
        if item["material"] and not _same_text(item["material"], material or ""):
            continue
        score = bool(item["model"]) + bool(item["material"])
        if best is None or score > best[0]:
            best = (score, item)
    return best[1] if best else None


def spec_option_excluded(settings: ShipperSettings, value: str) -> bool:
    """공개(화면·LSY): 이 화주가 재질 구분 선택지에서 뺀 값인지(spec_option_exclude, 화주 설정 파일).
    선택지 value('깊이 2.5cm 이상, 가열조리용')에 뺄 글자('깊이 2.5cm 이상')가 들어 있으면(빈칸 무시) 뺀다.
    선택지에서만 빼며, 이미 저장된 값·과거 기록은 그대로 둔다."""
    words = rule(settings, "spec_option_exclude", None)
    flat = "".join(str(value or "").split())
    return any(isinstance(w, str) and w.strip() and "".join(w.split()) in flat for w in words or [])


def rule(settings: ShipperSettings, key: str, fallback: object = None) -> object:
    """스위치 값 읽기(ShipperSettings에 선언 안 된 키도 extra로 들어 있다)."""
    return getattr(settings, key, fallback)
