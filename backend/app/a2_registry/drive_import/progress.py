"""드라이브 가져오기 진행 상황(화면 진행 바용, 12/07 LSY). 메모리에만 두고 화주별 1개.
값: {stage, done, total} — stage는 'download'(수입신고서·성적서 내려받기) · 'register'(등록) · 'item_codes'(선적서류 수입신고서 읽기)."""

from threading import Lock

_lock = Lock()
_now: dict[str, dict] = {}


def set_progress(shipper_id: str, stage: str, done: int, total: int) -> None:
    with _lock:
        _now[shipper_id] = {"stage": stage, "done": done, "total": total}


def clear(shipper_id: str) -> None:
    with _lock:
        _now.pop(shipper_id, None)


def get(shipper_id: str) -> dict:
    with _lock:
        return dict(_now.get(shipper_id) or {"stage": "", "done": 0, "total": 0})
