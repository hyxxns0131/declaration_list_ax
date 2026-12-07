"""화주 설정 → A1·A3에 주입: get_rules(shipper_id). 담당: JUJ [신규] A4-2

3단으로 합친다(팀 협의 11/30: 저장소 파일은 기본값으로 읽기만, 화면 저장 값은 DATA_DIR):
  rules/default.json(공통 기본값) → rules/shippers/<id>.json(기본 화주 A·B) → DATA_DIR/shipper_settings.json(화면 저장 값)
등록 안 된 화주는 공통 기본값으로 시작한다(RULES 11-9 '새 화주 기본값').
코드에 화주 이름을 쓰지 않는다(AGENTS 원칙 2).
"""

import json
import re
from pathlib import Path
from typing import TYPE_CHECKING

from app.a4_settings.shippers import overrides
from app.core.config import REPO_ROOT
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
    return ShipperSettings.model_validate(data)


def get_rules(shipper_id: str, rules_dir: Path = RULES_DIR) -> ShipperSettings:
    """A0·A1·A2·A3가 부르는 공개 함수. 모양(인자·반환)은 바꾸지 않는다."""
    default = _load(rules_dir / "default.json")
    shipper = {**base_layer(shipper_id, rules_dir), **saved_values(shipper_id)}
    return merge_rules(default, shipper, shipper_id)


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
    '실적 구분 기준'(사용 가능한 실적 비교 조건)과 다른 설정이다. 모르는 값은 None으로 돌려준다."""
    v = rule(get_rules(shipper_id, rules_dir), "folder_search_basis")
    return v if v in FOLDER_SEARCH_BASES else None


# 표의 구분 칸(LSY 요청, JUJ 12/07): 검역이력·판단 수정 표 맨 앞에 보여줄 검역이력 칸 이름.
# 값은 core/schema/history.py 열 이름 그대로(모델명만 뽑은 값 같은 새 칸이 아니다). 고를 수 있는 값은 rules/catalog.json과 같게.
HISTORY_DIFF_COLUMNS = (C_NAME_KO, C_NAME_EN, C_RECORD)


def history_diff_column(shipper_id: str, rules_dir: Path = RULES_DIR) -> str | None:
    """공개(LSY 읽기용): 표의 구분 칸 = 검역이력 열 이름('한글 제품명(모델넘버)'·'영문 제품명'·'실적접수번호 (승인일)') | None.

    None = '기본값 사용'(설정 비움·모르는 값). 이때의 기존 방식은 **LSY가 표 쪽에서** 적용한다:
    folder_search_basis가 'model'이면 한글 제품명(모델넘버), 'record'면 영문 제품명.
    이 함수는 저장된 값만 돌려주고 기존 방식을 대신 계산하지 않는다(표 연결은 LSY FinalEditTable·groupDiff,
    docs/notes/JUJ/history-diff-column.md)."""
    v = rule(get_rules(shipper_id, rules_dir), "history_diff_column")
    return v if v in HISTORY_DIFF_COLUMNS else None


def rule(settings: ShipperSettings, key: str, fallback: object = None) -> object:
    """스위치 값 읽기(ShipperSettings에 선언 안 된 키도 extra로 들어 있다)."""
    return getattr(settings, key, fallback)
