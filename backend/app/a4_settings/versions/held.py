"""core가 아직 받지 못하는 규칙 버전 기록을 이 PC에 보관한다(건너뛰지 않음). 담당: JUJ (규칙 버전 기준 확정 12/03)

보관하는 경우(12/05부터):
- 신규 화주만: core pseudonym()·표 check가 A~Z 한 글자만 받는다(새 화주의 시작일 미상도 함께 표시).
- 기본 화주(A·B)의 시작일 미상은 더 이상 보관하지 않는다 — core·표가 start_unknown을 받는다
  (마이그레이션 20261204000000_rule_versions_v2). 예전에 보관한 시작일 미상 기록은 지우지도, 자동으로 올리지도 않고
  읽기 전용으로 보인다(이름은 보관 key로 고정, naming.held_label). 여기 기록은 읽기·추가만 한다.

파일: DATA_DIR/rule_versions_held.jsonl (git 제외 data/ 안, PC 밖으로 나가지 않음).
- 한 줄 = core save_version과 같은 내용 + started_at(시각·시간대 그대로, 미상이면 None)
  + 내부 화주 id(S0003 등)와 표시 가명(C사 등)을 따로.
- 실명은 넣지 않는다: 규칙에서 화주 이름·실명 목록을 빼고(service.rules_of), 화주명·연락처를 core mask_screen으로 가린다.
"""

import json
import logging
import time
import uuid
from datetime import datetime
from pathlib import Path

from app.core.config import get_settings

log = logging.getLogger(__name__)

FILE = "rule_versions_held.jsonl"

START_UNKNOWN = "start_unknown"
NEW_SHIPPER = "new_shipper"


def _path() -> Path:
    return get_settings().data_path / FILE


def read_all() -> list[dict]:
    p = _path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


# 쓰기 실패(파일 잠김·권한·디스크) 대비(12/09): 잠깐 실패는 그 자리에서 몇 번 더 쓰고,
# 그래도 못 쓰면 대기 파일(PENDING_FILE)에 두었다가 다음 저장 때 보관 순서대로 먼저 쓴다.
# 대기 파일에도 못 쓰면 메모리에만 둔다(이때만 프로그램을 끄면 사라짐) → 부르는 쪽이 그 차이를 알린다.
PENDING_FILE = "rule_versions_held_pending.jsonl"
WRITE_TRIES = 3
WRITE_WAIT_SECONDS = 0.2
_pending: list[dict] = []  # 대기 파일에도 못 쓴 기록(마지막 수단)


def _pending_path() -> Path:
    return get_settings().data_path / PENDING_FILE


def _append_once(path: Path, line: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(line)


def _write_once(line: str) -> None:
    _append_once(_path(), line)


def _retry(fn, line: str) -> None:
    for n in range(WRITE_TRIES):
        try:
            fn(line)
            return
        except OSError:
            if n == WRITE_TRIES - 1:
                raise
            time.sleep(WRITE_WAIT_SECONDS)


def _line(item: dict) -> str:
    return json.dumps(item, ensure_ascii=False) + "\n"


def _write(item: dict) -> None:
    _retry(_write_once, _line(item))


def _read_pending_file() -> list[dict]:
    p = _pending_path()
    if not p.exists():
        return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def _rewrite_pending_file(items: list[dict]) -> None:
    """남은 대기 기록으로 대기 파일을 바꾼다(임시 파일 → 교체). 남은 게 없으면 지운다."""
    p = _pending_path()
    if not items:
        p.unlink(missing_ok=True)
        return
    tmp = p.with_suffix(".tmp")
    tmp.write_text("".join(_line(x) for x in items), encoding="utf-8")
    tmp.replace(p)


def pending() -> list[dict]:
    """아직 보관 파일에 못 쓴 기록(대기 파일 + 메모리, 보관 순서)."""
    return _read_pending_file() + list(_pending)


def _queue(item: dict) -> bool:
    """대기 목록에 넣는다. 대기 파일에 남겼으면 True(재시작해도 유지), 메모리에만 두었으면 False."""
    try:
        _retry(lambda line: _append_once(_pending_path(), line), _line(item))
        return True
    except OSError:
        _pending.append(item)
        return False


def flush_pending() -> int:
    """대기 기록을 보관 순서대로 쓴다. 쓴 개수. 중간에 실패하면 나머지는 그대로 남긴다."""
    try:
        queued = _read_pending_file()
    except OSError:
        queued = []
    items = queued + list(_pending)
    done = 0
    for item in items:
        try:
            _write(item)
        except OSError:
            break
        done += 1
    if not done:
        return 0
    rest = items[done:]
    n_file = max(0, len(queued) - done)
    try:
        _rewrite_pending_file(rest[:n_file])
    except OSError:
        log.warning("held pending file rewrite failed")
    del _pending[: max(0, done - len(queued))]
    return done


def add(
    shipper_id: str,
    *,
    pseudonym: str | None,
    reasons: list[str],
    started_at: str | None,
    valid_to: str | None,
    changed: list[dict],
    rules: dict,
    snapshot: dict,
) -> dict:
    """한 줄 추가(덧붙이기만). 돌려주는 값 = 저장한 기록.
    대기 기록이 있으면 먼저 쓴다(순서 유지). 끝내 못 쓰면 이 기록을 대기 목록에 넣고 PendingWrite를 던진다."""
    from app.core.masking import mask_screen  # 늦게 불러 순환 import를 피한다

    item = mask_screen(
        {
            "key": uuid.uuid4().hex[:12],
            "shipper_id": shipper_id,  # 내부 id(S0003 등). Supabase에는 올리지 않는다
            "pseudonym": pseudonym,  # 표시 가명(C사 등, 화주 약칭에서). 통관고유부호·실명은 넣지 않는다
            "reasons": reasons,
            "started_at": started_at,
            "start_unknown": started_at is None,
            "valid_to": valid_to,
            "changed": changed,
            "rules": rules,
            "snapshot": snapshot,
            "held_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        }
    )
    flush_pending()
    if pending():  # 앞 기록을 아직 못 썼으면 순서가 바뀌지 않게 뒤에 줄 세운다
        durable = _queue(item)
        raise PendingWrite(item, len(pending()), durable)
    try:
        _write(item)
    except OSError:
        durable = _queue(item)
        raise PendingWrite(item, len(pending()), durable) from None
    return item


class PendingWrite(Exception):
    """PC 보관 파일에 쓰지 못해 대기 목록에 둔 기록(item), 대기 개수(count),
    대기 파일에 남겼는지(durable: True면 재시작해도 유지, False면 메모리에만)."""

    def __init__(self, item: dict, count: int, durable: bool):
        super().__init__("held record pending")
        self.item = item
        self.count = count
        self.durable = durable


def for_shipper(shipper_id: str) -> list[dict]:
    """그 화주의 보관 기록(최신 먼저)."""
    return [x for x in reversed(read_all()) if x.get("shipper_id") == shipper_id]


def get(shipper_id: str, key: str) -> dict | None:
    return next((x for x in for_shipper(shipper_id) if x.get("key") == key), None)
