"""화주 설정 조회·저장·추가. 담당: JUJ [개선] A4-1 (기존 CompanyRules 코드 → rules/*.json 설정)

- 규칙 목록·설명: rules/catalog.json. 기본값: rules/default.json + rules/shippers/<id>.json(기본 화주 A·B, 읽기만).
  화면 저장 값: DATA_DIR/shipper_settings.json(overrides.py, 기본과 다른 키만). 저장소 rules 파일에는 쓰지 않는다(팀 협의 11/30).
- 저장 전 검증: 모르는 키는 거절. 신고 묶음 조건은 모두 끌 수 있다(12/07). 화주 id는 영문·숫자만(가명).
- 공통(기본)과 다르게 켠 '예외' 스위치는 exceptions[]에 키·이유·근거·시작 시점을 남긴다(RULES 11-12).
- 새 화주 = 통관고유부호 + 화주 별칭만 받는다. 내부 id(S0003…)는 자동 생성, 규칙은 default.json 그대로(A4-1 개편 11/26).
  통관고유부호는 DATA_DIR/shipper_registry.json에만 저장하고 규칙 파일·파일명·로그·audit·오류 문구에 쓰지 않는다.
- 화주 삭제(HS 요청 11/25): 기본 화주 A·B는 지울 수 없다. 지우지 않고 DATA_DIR/deleted_shippers/<id>-<시각>.json으로 옮겨 둔다.
"""

import copy
import json
import logging
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from pydantic import ValidationError

from app.a4_settings.drive_folders import service as drive_folders
from app.a4_settings.engine.service import (
    NOT_OVERRIDABLE,
    RULES_DIR,
    UNSET,
    base_layer,
    blank_unset,
    merge_rules,
    merged_rules,
    never_unset_keys,
    normalize_record_spec_match,
    preview_rules,
    unset_keys,
    view_rules,
)
from app.a4_settings.shippers import identity, overrides, registry
from app.a4_settings.versions import service as versions
from app.core.config import get_settings
from app.core.errors import AppError
from app.core.schema.shipper import ShipperSettings
from app.core.storage import local_db

log = logging.getLogger(__name__)

ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
DEFAULT_SHIPPERS = frozenset({"A", "B"})  # 기본 화주: 삭제 불가 (HS 요청 11/25)

# 중복·삭제 사유 코드 (형식 사유는 identity.py)
DUPLICATE = "duplicate"  # 지금 쓰는 화주(등록 중 포함)의 부호·화주명과 같음
# 12/11: 이 PC에서 삭제했지만 팀 공유 화주 표(Supabase)에는 아직 살아 있는 화주의 부호. 공유 표 create_shipper가 같은 부호를
# 그 화주로 돌려주므로(삭제는 공유 표에 반영되지 않음) 새로 등록할 수 없다. 근거: 받기(pull)가 등록부 상태를 공유 표 값
# (active)으로 맞춰 둔 항목인데 이 PC 설정에는 삭제 표시가 있음. 공유 표에서 삭제되면 받기가 등록부를 deleted로 바꿔 풀린다.
DELETED_SHARED = "deleted_shared"
# 삭제된 화주의 부호는 막지 않는다(12/10): 새 id·새 내부 가명으로 따로 만들고, 삭제 전 설정·실적·확정값·
# 드라이브 연결·버전 기록은 가져오거나 잇지 않는다(모두 id·가명 기준이라 새 화주와 섞이지 않음). 삭제된 쪽 기록은 그대로 둔다.

# 서버 문구. 입력값(특히 통관고유부호)은 넣지 않는다.
CODE_MESSAGES = {
    identity.REQUIRED: "통관고유부호를 입력해 주세요.",
    identity.FORMAT: "통관고유부호 형식이 맞지 않습니다.",
    identity.PROD_TEST_BLOCKED: "운영 환경에서는 가상(TEST) 부호를 등록할 수 없습니다.",
    identity.PROD_NOT_READY: "실제 통관고유부호 형식이 확정되기 전이라 운영 환경에서는 등록할 수 없습니다.",
    DUPLICATE: "현재 사용 중인 화주의 통관고유부호입니다.",
    DELETED_SHARED: "이 PC에서 삭제한 화주의 통관고유부호인데, 팀 공유 화주 목록에는 아직 남아 있어 새로 등록할 수 없습니다(공유 목록 삭제 반영 필요).",
}
# 화주명(2차 기업 미팅 12/08: '화주 별칭' → '화주명', 실제 화주명 허용). 응답·오류 문구에 입력값을 넣지 않는다.
NAME_MESSAGES = {
    identity.REQUIRED: "화주명을 입력해 주세요.",
    identity.TOO_LONG: "화주명이 너무 깁니다.",
    identity.FORMAT: "화주명에 쓸 수 없는 글자(꺾쇠·제어 문자)가 있습니다.",
    DUPLICATE: "이미 등록된 화주명입니다.",
}


def catalog(rules_dir: Path = RULES_DIR) -> dict:
    return json.loads((rules_dir / "catalog.json").read_text(encoding="utf-8"))


def default(rules_dir: Path = RULES_DIR) -> dict:
    return json.loads((rules_dir / "default.json").read_text(encoding="utf-8"))


def rule_index(cat: dict) -> dict[str, dict]:
    return {r["key"]: r for g in cat["groups"] for r in g["rules"]}


def known_keys(cat: dict) -> set[str]:
    return set(rule_index(cat)) | set(cat.get("meta_keys", []))


def _path(shipper_id: str, rules_dir: Path) -> Path:
    if not ID_RE.match(shipper_id):
        raise AppError("invalid_input", "화주 id는 영문·숫자 20자 이내(가명)로 정하세요.")
    return rules_dir / "shippers" / f"{shipper_id}.json"


def exists(shipper_id: str, rules_dir: Path = RULES_DIR) -> bool:
    """살아 있는 화주인지(팀 협의 11/30).
    - 삭제 표시(DATA_DIR) 또는 등록부 deleted면 아님
    - 저장소 화주 파일(A·B, 예전 방식으로 만든 파일)이 있으면 맞음
    - 화면에서 추가한 화주는 DATA_DIR created 항목 + 등록부 active일 때만(등록 도중 실패로 남은 항목은 숨김)"""
    if not ID_RE.match(shipper_id) or shipper_id in overrides.deleted_ids():
        return False
    reg = registry.load()["shippers"].get(shipper_id)
    status = reg.get("status") if isinstance(reg, dict) else None
    if status == registry.DELETED:
        return False
    if (rules_dir / "shippers" / f"{shipper_id}.json").exists():
        return True
    e = overrides.entry(shipper_id)
    return bool(e and e.get("created") and status == registry.ACTIVE)


def list_shippers(rules_dir: Path = RULES_DIR) -> list[dict]:
    """저장소 화주(A·B, 예전 방식으로 만든 파일 포함) + 화면에서 추가한 화주(DATA_DIR). 삭제된 화주는 빼고 id당 한 번."""
    ids = {p.stem for p in (rules_dir / "shippers").glob("*.json")} | set(overrides.created_ids())
    only = get_settings().visible_shippers  # VISIBLE_SHIPPER_IDS(배포 시연용, 12/13). None이면 전부
    if only is not None:
        ids &= only
    out = []
    for sid in sorted(ids):
        if not exists(sid, rules_dir):
            continue
        s = merged_rules(sid, rules_dir)  # 이름만 쓴다(미설정 화주도 목록에 보여야 함)
        out.append({"shipper_id": s.shipper_id, "display_name": shipper_name(sid, rules_dir)})
    return out


def shipper_name(shipper_id: str, rules_dir: Path = RULES_DIR) -> str:
    """화면에 보이는 화주명(2차 기업 미팅 12/08). 등록부(DATA_DIR)에 화주명이 있으면 그 값, 없으면(기본 A사·B사,
    예전 방식으로 등록한 화주) 지금까지의 이름(규칙 display_name) 그대로 — 기존 이름은 바꾸지 않는다.
    화면 전용이다. 규칙 버전·드라이브·품목사항 등은 규칙 display_name(가명 'C사' 등)을 계속 쓴다."""
    e = registry.load()["shippers"].get(shipper_id) or {}
    name = str(e.get("shipper_name") or "").strip()
    return name or merged_rules(shipper_id, rules_dir).display_name


def get_shipper(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    _path(shipper_id, rules_dir)  # id 형식 검사(기존과 같은 invalid_input)
    if not exists(shipper_id, rules_dir):
        raise AppError("not_found", f"화주 {shipper_id} 설정이 없습니다.", 404)
    unset = unset_keys(shipper_id)
    merged = view_rules(
        shipper_id, rules_dir
    ).model_dump()  # 미설정 항목은 None(기본값으로 채우지 않음)
    base = default(rules_dir)
    diff = sorted(
        k
        for k in rule_index(catalog(rules_dir))
        if k in merged and k not in unset and merged.get(k) != base.get(k)
    )
    # 이 화주의 저장소 기본(default.json + 저장소 화주 파일, 화면 저장 값 제외) — 화면 '기본 순서로 돌아가기' 등(12/08)
    shipper_default = merge_rules(base, base_layer(shipper_id, rules_dir), shipper_id)
    return {
        "settings": merged,
        "differs_from_default": diff,
        "default": base,
        "shipper_default": shipper_default.model_dump(),
        "shipper_name": shipper_name(
            shipper_id, rules_dir
        ),  # 화면 표시용(settings 밖 — 저장·규칙 버전에 안 들어감)
        "unset_keys": unset,  # 아직 고르지 않은 규칙 키(12/08). '사용 안 함'(false·빈 값)과 구분
    }


# 화주별 특이사항(서술형 메모, 12/07): 규칙이 아니라 메모. catalog meta_keys에 있고 규칙 버전에서 뺀다(versions EXCLUDED_KEYS)
NOTES_KEY = "shipper_notes"
NOTES_MAX = 4000


# 재질·실적 재질 구분 설정(12/07): ① 실적별 재질 구분 고정 표, A사처럼 선택지에서 뺄 재질 구분(화주 설정 파일 전용)
OVERRIDES_KEY = "record_spec_overrides"
SPEC_EXCLUDE_KEY = "spec_option_exclude"
OVERRIDE_FIELDS = ("record_no", "model", "material", "spec")


def normalize_input(data: dict) -> dict:
    """저장 전에 고치는 것만: record_spec_match 이전 형식(null·'any') → inherit·ignore,
    실적별 재질 구분 고정 표의 글자 앞뒤 빈칸 지우기(모르는 모양은 그대로 둬 검증에서 거절)."""
    out = dict(data)
    if "record_spec_match" in out:
        out["record_spec_match"] = normalize_record_spec_match(out["record_spec_match"])
    rows = out.get(OVERRIDES_KEY)
    if isinstance(rows, list):
        out[OVERRIDES_KEY] = [
            {k: (v.strip() if isinstance(v, str) else v) for k, v in r.items()}
            if isinstance(r, dict)
            else r
            for r in rows
        ]
    return out


def _check_spec_overrides(r: dict, value: object) -> None:
    """실적접수번호·재질 구분은 꼭, 모델명·재질은 선택. 재질 구분은 선택지 값 또는 직접 입력(선택지 검사 안 함 —
    선택지에서 뺀 값·과거 값도 그대로 보존)."""
    label, limit = r["label"], int(r.get("max_rows", 200))
    if not isinstance(value, list) or len(value) > limit:
        raise AppError("invalid_input", f"{label}: {limit}줄 이내 목록이어야 합니다.")
    seen: set[tuple[str, str, str]] = set()
    for i, row in enumerate(value, 1):
        if not isinstance(row, dict) or set(row) - set(OVERRIDE_FIELDS):
            raise AppError(
                "invalid_input",
                f"{label} {i}번째 줄: 실적접수번호·모델명·재질·재질 구분만 적을 수 있습니다.",
            )
        if any(
            not isinstance(row.get(k, ""), str) or len(row.get(k, "")) > 200
            for k in OVERRIDE_FIELDS
        ):
            raise AppError(
                "invalid_input", f"{label} {i}번째 줄: 칸마다 200자 이내 글자로 적어 주세요."
            )
        if not row.get("record_no"):
            raise AppError("invalid_input", f"{label} {i}번째 줄: 실적접수번호를 적어 주세요.")
        if not row.get("spec"):
            raise AppError(
                "invalid_input", f"{label} {i}번째 줄: 재질 구분을 고르거나 적어 주세요."
            )
        key = tuple(
            "".join(row.get(k, "").split()).casefold() for k in ("record_no", "model", "material")
        )
        if key in seen:
            raise AppError(
                "invalid_input", f"{label} {i}번째 줄: 같은 실적·모델명·재질 줄이 이미 있습니다."
            )
        seen.add(key)


def validate(data: dict, rules_dir: Path = RULES_DIR) -> ShipperSettings:
    cat = catalog(rules_dir)
    data = normalize_input(data)
    unknown = set(data) - known_keys(cat)
    if unknown:
        raise AppError("unknown_key", f"모르는 설정 키: {', '.join(sorted(unknown))}")
    idx = rule_index(cat)
    for key, value in data.items():
        r = idx.get(key)
        if not r:
            continue
        t = r["type"]
        if t == "text":  # 현품 사진 대상 제품·모델 등 자유 입력(빈칸 허용, 길이 제한)
            limit = int(r.get("max_length", 2000))
            if not isinstance(value, str) or len(value) > limit:
                raise AppError("invalid_input", f"{r['label']}: {limit}자 이내 글자로 적어 주세요.")
        if t == "spec_overrides":
            _check_spec_overrides(r, value)
            continue
        if t == "bool" and not isinstance(value, bool):
            raise AppError("invalid_input", f"{r['label']}: 켬/끔 값이어야 합니다.")
        if t == "int" and value is not None and (not isinstance(value, int) or value < 1):
            raise AppError("invalid_input", f"{r['label']}: 1 이상 숫자이거나 비워 두세요.")
        if t in ("multi", "order") and not isinstance(value, list):
            raise AppError("invalid_input", f"{r['label']}: 목록이어야 합니다.")
        if t == "select_list" and not isinstance(value, list):
            raise AppError("invalid_input", f"{r['label']}: 목록이어야 합니다.")
        if t == "select" and value is not None and not isinstance(value, str):
            raise AppError("invalid_input", f"{r['label']}: 고를 수 없는 값입니다.")
        if t == "select" and value is None and r.get("allow_unset"):
            continue  # '설정 필요'(아직 안 고름) 허용: 근거 없는 기본값을 두지 않는 규칙(예: 자료 폴더 검색 기준)
        if t in ("multi", "order", "select", "select_list"):
            allowed = {o["value"] for o in r.get("options", [])}
            vals = value if isinstance(value, list) else [value]
            bad = [v for v in vals if v not in allowed]
            if bad:
                raise AppError("invalid_input", f"{r['label']}: 고를 수 없는 값 {bad}")
    excl = data.get(SPEC_EXCLUDE_KEY, [])
    if not isinstance(excl, list) or not all(isinstance(w, str) for w in excl):
        raise AppError("invalid_input", "재질 구분 선택지 제외 목록은 글자 목록이어야 합니다.")
    if not isinstance(data.get("color_skip_on_top", False), bool):
        raise AppError(
            "invalid_input", "화면 배치 스위치(color_skip_on_top)는 켬/끔 값이어야 합니다."
        )
    notes = data.get(NOTES_KEY)
    if NOTES_KEY in data and (not isinstance(notes, str) or len(notes) > NOTES_MAX):
        raise AppError("invalid_input", f"화주별 특이사항: {NOTES_MAX}자 이내 글자로 적어 주세요.")
    for ex in data.get("exceptions", []) or []:
        if not isinstance(ex, dict) or not ex.get("key") or not ex.get("reason"):
            raise AppError("invalid_input", "예외에는 키와 이유가 있어야 합니다(RULES 11-12).")
    try:
        merged = {**default(rules_dir), **data}
        return ShipperSettings.model_validate(merged)
    except ValidationError:
        raise AppError("invalid_input", "설정 값을 확인해 주세요.") from None


def _exceptions_check(data: dict, rules_dir: Path) -> None:
    """예외 스위치(catalog exception=true)를 기본과 다르게 켰으면 이유가 있어야 한다."""
    cat, base = catalog(rules_dir), default(rules_dir)
    keys = {e.get("key") for e in data.get("exceptions", []) or []}
    for key, r in rule_index(cat).items():
        if r.get("exception") and key in data and data[key] != base.get(key) and key not in keys:
            raise AppError(
                "reason_required",
                f"'{r['label']}'은(는) 화주 요청 예외입니다. 켜는 이유를 적어 주세요.",
            )


def save_shipper(
    shipper_id: str, data: dict, rules_dir: Path = RULES_DIR, unset: list[str] | None = None
) -> dict:
    """화면 저장 → DATA_DIR/shipper_settings.json. 저장소 rules 파일에는 쓰지 않는다(팀 협의 11/30).
    기준(default.json + 저장소 화주 파일)과 다른 키만 values에 둔다. 보내지 않은 키는 이전 저장 값을 유지한다."""
    return save_shipper_tracked(shipper_id, data, rules_dir, unset).out


class TrackedSave(NamedTuple):
    """save_shipper_tracked 결과. before·after = 같은 잠금 안에서 읽은 저장 직전·직후 규칙.
    previous_rules_since = 저장 직전 규칙이 적용되기 시작한 시각(그 규칙을 저장한 때, 시간대 포함).
    규칙이 바뀐 저장에서만 기록하므로 버전 기록 전부터 쓰던 규칙이면 None(최초 버전 시작일은 PM 확인 중)."""

    out: dict
    before: ShipperSettings
    after: ShipperSettings
    previous_rules_since: str | None
    before_unset: tuple[
        str, ...
    ] = ()  # 저장 직전·직후 미설정 키(새 화주, 12/09) — 버전 기록·비교에 함께
    after_unset: tuple[str, ...] = ()


def _next_unset(shipper_id: str, data: dict, unset: list[str] | None) -> set[str]:
    """저장 뒤에도 미설정으로 남을 키. 지금 미설정인 키 안에서만 고른다(기존 화주·이미 고른 키를 미설정으로 되돌리지 않음).
    unset을 주면(화면) 그 목록 그대로, 안 주면 보낸 키는 고른 것으로 본다."""
    current = set(unset_keys(shipper_id))
    if unset is None:
        return current - set(data)
    # 값을 함께 보낸 키만 '고름'이 될 수 있다(목록에서만 빼고 값을 안 보내면 기본값이 쓰이므로 막는다)
    return (current & {str(k) for k in unset}) | (current - set(data))


def save_shipper_tracked(
    shipper_id: str, data: dict, rules_dir: Path = RULES_DIR, unset: list[str] | None = None
) -> TrackedSave:
    """save_shipper와 같고, 규칙 버전 기록(AGENTS 5-6, versions/service.py)에 필요한 값을 함께 돌려준다.
    실제 규칙이 바뀐 저장이면 설정 항목에 rules_since(이 규칙의 적용 시작 시각)를 같이 남긴다.
    미설정(12/08): unset = 아직 고르지 않은 채로 둘 규칙 키. 그 키의 값은 저장하지 않고(기본값으로 채우지 않음)
    목록으로만 남긴다. 미설정 → 값이 생기면 규칙이 바뀐 것으로 본다(규칙 버전 비교도 미설정 = None)."""
    _path(shipper_id, rules_dir)  # id 형식 검사(기존과 같은 invalid_input)
    if not exists(shipper_id, rules_dir):
        raise AppError("not_found", f"화주 {shipper_id} 설정이 없습니다.", 404)
    still_unset = _next_unset(shipper_id, data, unset)
    data = {
        k: v for k, v in data.items() if k not in still_unset
    }  # 미설정 키 값(None)은 검증·저장하지 않음
    data = normalize_input(data)
    data["shipper_id"] = shipper_id
    validate(data, rules_dir)
    _exceptions_check(data, rules_dir)
    incoming = {k: v for k, v in data.items() if k not in NOT_OVERRIDABLE}
    try:
        # 읽기 → 고치기 → 저장을 한 잠금 안에서(동시 저장 시 한쪽 값이 사라지지 않게)
        with registry.locked():
            if not exists(shipper_id, rules_dir):  # 잠금을 기다리는 사이 삭제됐을 수 있다
                raise AppError("not_found", f"화주 {shipper_id} 설정이 없습니다.", 404)
            base = {**default(rules_dir), **base_layer(shipper_id, rules_dir)}
            store = overrides.load()
            entry = dict(store["shippers"].get(shipper_id) or {})
            values = dict(entry.get("values") or {})
            for k, v in incoming.items():
                if base.get(k) == v:
                    values.pop(k, None)  # 기준과 같아지면 저장 값에서 뺀다(기준 값이 그대로 쓰임)
                else:
                    values[k] = v
            for k in still_unset:
                values.pop(k, None)
            # 저장 직전·직후 규칙(같은 잠금 안). 미설정 항목은 None으로 비교한다(처리용 get_rules는 쓰지 않음)
            before = view_rules(shipper_id, rules_dir)
            after = blank_unset(preview_rules(shipper_id, values, rules_dir), still_unset)
            # never_unset 키(12/10)는 예전 목록에 남아 있어도 미설정으로 보지 않는다(정리만으로 '규칙 변경'이 되지 않게)
            before_unset = tuple(sorted(set(entry.get(UNSET) or []) - never_unset_keys(rules_dir)))
            after_unset = tuple(sorted(still_unset))
            previous_since = entry.get("rules_since")
            entry["values"] = values
            if still_unset:
                entry[UNSET] = sorted(still_unset)
            else:
                entry.pop(UNSET, None)
            entry["saved_at"] = datetime.now().isoformat(timespec="seconds")
            # 미설정 목록도 비교(12/09): 미설정 → '기본값 사용'(None)처럼 값이 같아 보여도 고른 것이면 규칙 변경
            if versions.rules_of(before, before_unset) != versions.rules_of(after, after_unset):
                # 설정 저장이 성공한 시점부터 새 규칙 적용 → 다음 버전 기록의 valid_from(바로 전 규칙을 저장한 날)
                # 마이크로초까지: 같은 초에 두 번 바꿔도 기간 id(행 rule_since·당시 규칙 조회 rules_at)가 겹치지 않게(12/04)
                now = datetime.now().astimezone()
                if previous_since and now.isoformat(timespec="microseconds") <= previous_since:
                    now = datetime.fromisoformat(previous_since) + timedelta(microseconds=1)
                entry["rules_since"] = now.isoformat(timespec="microseconds")
            store["shippers"][shipper_id] = entry
            overrides.save(store)
    except registry.LockTimeout:
        raise AppError(
            "busy", "다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None
    local_db.audit("settings_save", shipper_id, ",".join(sorted(values)))
    return TrackedSave(
        get_shipper(shipper_id, rules_dir), before, after, previous_since, before_unset, after_unset
    )


# ── 신규 화주 등록 (통관고유부호 + 화주 별칭, A4-1 개편 11/26) ──


def code_config(rules_dir: Path = RULES_DIR) -> dict:
    return json.loads((rules_dir / "customs_code.json").read_text(encoding="utf-8"))


def _is_dev(cfg: dict) -> bool:
    return identity.is_dev(get_settings().app_env, cfg)


def _backup_dir() -> Path:
    return get_settings().data_path / "deleted_shippers"


def _used_seqs(data: dict, rules_dir: Path, prefix: str) -> list[int]:
    """이미 쓴 순번: 등록부·DATA_DIR 설정(삭제 표시 포함)·예전 규칙 파일·삭제 백업. 삭제된 id를 다시 쓰지 않기 위해."""
    names = list(data["shippers"])
    names += list(overrides.load()["shippers"])
    names += [p.stem for p in (rules_dir / "shippers").glob("*.json")]
    if _backup_dir().exists():
        names += [p.stem.split("-")[0] for p in _backup_dir().glob("*.json")]
    seqs = [s for s in (identity.parse_seq(n, prefix) for n in names) if s is not None]
    return [*seqs, int(data.get("last_seq", 0))]


def _taken(data: dict, cfg: dict, dev: bool, rules_dir: Path) -> tuple[set, set, set]:
    """(쓰는 중인 부호, 다시 쓰지 않을 내부 가명, 쓰는 중인 화주명 비교 키). 삭제·중단된 화주의 부호·화주명은 넣지 않는다."""
    shippers_dir = rules_dir / "shippers"
    codes: set[str] = set()
    aliases: set[str] = set()
    names: set[str] = set()
    reg = data["shippers"]
    created = set(overrides.created_ids())  # DATA_DIR 신규 화주(삭제 표시 제외)
    for sid, e in reg.items():
        status = e.get("status")
        live = status == registry.PENDING or (
            status == registry.ACTIVE
            and (sid in created or (shippers_dir / f"{sid}.json").exists())
        )
        if e.get(
            "alias"
        ):  # 삭제·중단된 화주의 가명도 다시 쓰지 않는다(규칙 버전·드라이브 폴더가 섞이지 않게)
            aliases.add(str(e["alias"]).upper())
        if live:
            codes.add(e["customs_code"])
            names.add(
                identity.name_key(
                    e.get("shipper_name") or identity.display_name(e.get("alias", ""))
                )
            )
    # 기본 화주 가상 부호(seed). 등록부에 같은 id가 있으면 등록부가 우선(실제 부호 전환 대비, 전환 기능은 범위 밖)
    for sid, s in cfg.get("seed", {}).items():
        if sid in reg:
            continue
        aliases.add(s["alias"])
        if (shippers_dir / f"{sid}.json").exists():
            names.add(identity.name_key(merged_rules(sid, rules_dir).display_name))
        if dev:  # 운영 환경에서는 가상 부호를 중복 대상으로 보지 않는다(어차피 TEST 차단)
            codes.add(s["customs_code"])
    # 등록부에 없는 기존 규칙 파일(예전 방식으로 만든 화주)의 id·이름도 별칭으로 예약
    for p in shippers_dir.glob("*.json"):
        if p.stem in reg:
            continue
        aliases.add(p.stem.upper())
        name = json.loads(p.read_text(encoding="utf-8")).get("display_name", "")
        aliases.add(str(name).strip().upper())
        names.add(identity.name_key(str(name)))
    return codes, aliases, names


def _deleted_but_shared(data: dict) -> set[str]:
    """이 PC에서 삭제 표시했지만 등록부 상태가 공유 표 기준 active인 화주의 부호(원문은 이 PC 등록부에만 있음)."""
    gone = overrides.deleted_ids()
    return {
        str(e["customs_code"])
        for sid, e in data["shippers"].items()
        if e.get("status") == registry.ACTIVE and sid in gone and e.get("customs_code")
    }


def _judge(
    code: str, name: str, data: dict, cfg: dict, dev: bool, rules_dir: Path
) -> tuple[str | None, str | None]:
    """형식 → 중복 순서로 (부호, 화주명) 사유 코드를 돌려준다(문제 없으면 None).
    화면 미리 검사(check_new_shipper)와 실제 등록(create_shipper)이 이 함수 하나로 같은 기준을 쓴다."""
    code_reason = identity.check_code_format(code, dev, cfg)
    name_reason = identity.check_name_format(name, cfg)
    codes, _aliases, names = _taken(data, cfg, dev, rules_dir)
    if code_reason is None and code in codes:
        code_reason = DUPLICATE
    elif code_reason is None and code in _deleted_but_shared(data):
        code_reason = DELETED_SHARED
    if name_reason is None and identity.name_key(name) in names:
        name_reason = DUPLICATE
    return code_reason, name_reason


def _field(reason: str | None, messages: dict) -> dict:
    return {
        "ok": reason is None,
        "reason": reason,
        "message": messages.get(reason, "") if reason else "",
    }


def check_new_shipper(customs_code: str, shipper_name: str, rules_dir: Path = RULES_DIR) -> dict:
    """화면의 미리 검사(잠금 없이 읽기만). 최종 판단은 create_shipper의 재검사. 응답에 부호를 넣지 않는다."""
    cfg = code_config(rules_dir)
    dev = _is_dev(cfg)
    data = registry.load()
    registry.reconcile(
        data, rules_dir / "shippers"
    )  # 메모리에서만 정리(저장은 create가 잠금 안에서)
    cr, ar = _judge(
        identity.normalize_code(customs_code),
        identity.normalize_name(shipper_name),
        data,
        cfg,
        dev,
        rules_dir,
    )
    return {
        "mode": "dev" if dev else "prod",
        "code": _field(cr, CODE_MESSAGES),
        "name": _field(ar, NAME_MESSAGES),
    }


def _raise_reasons(cr: str | None, ar: str | None) -> None:
    if cr is None and ar is None:
        return
    msgs = [m for m in (CODE_MESSAGES.get(cr or ""), NAME_MESSAGES.get(ar or "")) if m]
    if cr == DELETED_SHARED:
        raise AppError("deleted_not_synced", " ".join(msgs), 409)
    status = 409 if DUPLICATE in (cr, ar) else 400
    raise AppError("exists" if status == 409 else "invalid_input", " ".join(msgs), status)


def create_shipper(
    customs_code: str,
    shipper_name: str,
    rules_dir: Path = RULES_DIR,
    shared_id: str | None = None,
    shared_alias: str | None = None,
) -> dict:
    """신규 화주 등록. 순서(계획 v3 3장): 정규화·형식 → 잠금 → 정리 → 중복 재검사 → id 생성
    → 등록부 pending → DATA_DIR 설정에 created 항목 → 등록부 active. 중간 실패는 이전 상태로 되돌린다.
    저장소 rules 폴더에는 파일을 만들지 않는다(팀 협의 11/30). 강제 종료로 pending이 남으면 reconcile이
    created 항목 유무로 active/abandoned를 정한다(created만 남고 등록부가 active가 아니면 목록에 안 보임)."""
    cfg = code_config(rules_dir)
    dev = _is_dev(cfg)
    code = identity.normalize_code(customs_code)
    name = identity.normalize_name(shipper_name)
    _raise_reasons(
        identity.check_code_format(code, dev, cfg), identity.check_name_format(name, cfg)
    )

    shippers_dir = rules_dir / "shippers"
    prefix = cfg.get("id_prefix", "S")
    try:
        with registry.locked():
            data = registry.load()
            if registry.reconcile(data, shippers_dir):
                registry.save(data)
            _raise_reasons(*_judge(code, name, data, cfg, dev, rules_dir))
            # 내부 가명(C·D…)은 서버가 정한다. 화면 밖(규칙 버전·드라이브·품목사항)은 이 가명만 쓴다(AGENTS 0-3)
            # 화주 공유 표(Supabase, 12/10)가 정한 id·가명이 있으면 그대로 쓴다(전 팀 공통, shared.create)
            al = shared_alias or identity.next_alias(_taken(data, cfg, dev, rules_dir)[1])
            sid = shared_id or identity.next_shipper_id(
                _used_seqs(data, rules_dir, prefix), prefix, int(cfg.get("id_digits", 4))
            )
            before = copy.deepcopy(data)
            data["last_seq"] = max(
                int(data.get("last_seq", 0)), identity.parse_seq(sid, prefix) or 0
            )
            data["shippers"][sid] = {
                "alias": al,
                "shipper_name": name,  # 화면 표시용 실제 화주명(이 파일 = DATA_DIR에만)
                "customs_code": code,
                "status": registry.PENDING,
                "created_at": datetime.now().isoformat(timespec="seconds"),
            }
            registry.save(data)

            store = overrides.load()
            store_before = copy.deepcopy(store)
            written = False
            try:
                body = {"shipper_id": sid, "display_name": identity.display_name(al)}
                validate(body, rules_dir)  # 나머지 규칙은 default.json이 채운다(부호는 쓰지 않음)
                if sid in store["shippers"] or (shippers_dir / f"{sid}.json").exists():
                    raise AppError("exists", "이미 쓰인 화주 id입니다. 다시 시도해 주세요.", 409)
                store["shippers"][sid] = {
                    "created": True,
                    "display_name": body["display_name"],
                    "values": {},
                    # 모든 업무 규칙을 '미설정'으로 시작(12/08). 공통 기본값을 자동으로 적용하지 않는다
                    # 단 never_unset 규칙(예: 세트 행 나누기, 12/10)은 기본값(false)으로 확정 상태에서 시작
                    UNSET: sorted(
                        set(rule_index(catalog(rules_dir))) - never_unset_keys(rules_dir)
                    ),
                    "created_at": datetime.now().isoformat(timespec="seconds"),
                    # 첫 규칙 기간(모두 미설정)의 시작 = 등록 시각(12/09). 없으면 첫 버전이 '시작일 미상
                    # (버전 기록 전부터 쓰던 규칙)'으로 남는데, 새 화주는 시작 시각을 안다
                    "rules_since": datetime.now().astimezone().isoformat(timespec="microseconds"),
                }
                overrides.save(store)
                written = True
                data["shippers"][sid]["status"] = registry.ACTIVE
                registry.save(data)
            except Exception as e:
                if written:
                    try:
                        overrides.save(store_before)
                    except Exception:  # 되돌리기 실패 → 등록부가 active가 아니므로 목록에 안 보임
                        log.warning("shipper settings rollback failed: %s", sid)
                try:
                    registry.save(before)
                except Exception:  # 되돌리기 실패 → 다음 등록 때 reconcile이 pending을 정리
                    log.warning("shipper registry rollback failed: %s", sid)
                if isinstance(e, AppError):
                    raise
                raise AppError(
                    "save_failed",
                    "저장에 실패해 이전 상태로 되돌렸습니다. 다시 시도해 주세요.",
                    500,
                ) from None
    except registry.LockTimeout:
        raise AppError(
            "busy", "다른 등록이 진행 중입니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None

    try:
        local_db.audit(
            "shipper_create", sid, date.today().isoformat()
        )  # id만, 부호·화주명은 남기지 않음
    except Exception:
        log.warning("audit failed: shipper_create %s", sid)
    return get_shipper(sid, rules_dir)


def delete_shipper(shipper_id: str, rules_dir: Path = RULES_DIR) -> dict:
    """화주 삭제(팀 협의 11/30). 기본 화주 A·B는 거절.
    - 저장소 rules 파일은 지우거나 옮기지 않는다. DATA_DIR 설정에 삭제 표시(deleted)만 남긴다.
    - 되살릴 수 있게 그 화주의 설정(저장소 파일 내용 + DATA_DIR 항목)을 DATA_DIR/deleted_shippers/<id>-<시각>.json에 복사해 둔다.
    - 등록부 항목은 지우지 않고 deleted로 표시한다(과거 기록 보존). 같은 부호는 새 화주로 다시 등록할 수 있다(12/10).
    - 순서: 백업 복사 → 설정 삭제 표시 → 등록부 deleted. 등록부 저장이 실패하면 설정 표시를 되돌린다."""
    if shipper_id.upper() in DEFAULT_SHIPPERS:
        raise AppError("default_shipper", "기본 화주(A사·B사)는 삭제할 수 없습니다.", 409)
    path = _path(shipper_id, rules_dir)
    if not exists(shipper_id, rules_dir):
        raise AppError("not_found", f"화주 {shipper_id} 설정이 없습니다.", 404)
    backup_dir = _backup_dir()
    backup_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    backup = backup_dir / f"{shipper_id}-{now.strftime('%Y%m%d-%H%M%S')}.json"
    try:
        with registry.locked():
            if not exists(shipper_id, rules_dir):  # 잠금을 기다리는 사이 삭제됐을 수 있다
                raise AppError("not_found", f"화주 {shipper_id} 설정이 없습니다.", 404)
            store = overrides.load()
            store_before = copy.deepcopy(store)
            entry = dict(store["shippers"].get(shipper_id) or {})
            repo_file = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
            snapshot = {
                "shipper_id": shipper_id,
                "deleted_at": now.isoformat(timespec="seconds"),
                "repo_file": repo_file,  # 예전 방식 화주의 저장소 파일 내용(파일 자체는 그대로 둠)
                "settings": entry,
            }
            with open(backup, "x", encoding="utf-8") as f:  # 같은 이름이 있으면 덮지 않는다
                f.write(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
            entry["deleted"] = True
            entry["deleted_at"] = snapshot["deleted_at"]
            store["shippers"][shipper_id] = entry
            try:
                overrides.save(store)
            except Exception:
                # 아직 아무것도 바뀌지 않았다: 이번 백업 복사본만 지운다(지우기 실패는 무시)
                try:
                    backup.unlink(missing_ok=True)
                except OSError:
                    log.warning("delete backup cleanup failed: %s", shipper_id)
                raise AppError(
                    "save_failed",
                    "삭제에 실패했습니다. 바뀐 것은 없습니다. 다시 시도해 주세요.",
                    500,
                ) from None
            try:
                data = registry.load()
                reg = data["shippers"].get(shipper_id)
                if reg is not None:
                    reg["status"] = registry.DELETED
                    reg["deleted_at"] = snapshot["deleted_at"]
                    registry.save(data)
            except Exception:
                restored = False
                try:
                    overrides.save(store_before)  # 삭제 표시를 되돌려 등록부와 맞춘다
                except Exception:
                    # 되돌리기 실패: 백업 복사본은 남긴다(삭제 표시가 남았으니 되살릴 근거가 필요)
                    log.warning("shipper settings rollback failed: %s", shipper_id)
                else:
                    restored = True
                    # 정상으로 되돌렸으면 이번 삭제의 백업 복사본도 지운다. 지우기 실패는 무시(오류 처리 유지)
                    try:
                        backup.unlink(missing_ok=True)
                    except OSError:
                        log.warning("delete backup cleanup failed: %s", shipper_id)
                raise AppError(
                    "save_failed",
                    "삭제에 실패해 이전 상태로 되돌렸습니다. 다시 시도해 주세요."
                    if restored
                    else "삭제 중 오류가 나 일부를 되돌리지 못했습니다. "
                    "백업(data/deleted_shippers)을 남겼으니 관리자 확인이 필요합니다.",
                    500,
                ) from None
            # 드라이브 폴더 연결 정보(DATA_DIR 파일)만 지운다. 실제 드라이브 폴더·파일은 건드리지 않는다.
            # 정리에 실패해도 화주 삭제는 끝까지 진행한다(남은 항목은 화주가 없어 folder_id_for가 쓰지 않음).
            try:
                drive_folders.forget_locked(shipper_id)
            except Exception:
                log.warning("drive folder link cleanup failed: %s", shipper_id)
    except registry.LockTimeout:
        raise AppError(
            "busy", "다른 작업이 진행 중입니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None
    except FileExistsError:
        raise AppError(
            "busy", "같은 시각의 삭제 백업이 있습니다. 잠시 후 다시 시도해 주세요.", 503
        ) from None
    local_db.audit("shipper_delete", shipper_id, backup.name)
    return {"ok": True, "shipper_id": shipper_id, "backup": backup.name}
