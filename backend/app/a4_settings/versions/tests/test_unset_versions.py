"""새 화주 미설정 상태의 규칙 버전 기록(12/09, 신규 화주 전체 검증에서 발견).

확인: 미설정이 남은 일부 저장도 버전이 기록된다(결과물 대신 '결과물 없음' 표시, 가짜 행·기본값 없음) /
기록 규칙에 미설정 키 목록이 남는다 / 같은 설정 재저장·메모만 저장은 기록 없음 / 미설정 → '기본값 사용'(None)도 변경 /
행이 있는데 미설정 때문에 결과물을 못 만들면 규칙은 기록하고 결과물은 '미기록'(이유·정할 항목·행 수)으로 남긴다 /
조회 오류도 규칙은 기록하고 결과물은 '조회 실패'로 비운다 / PC 보관 쓰기 실패는 재시도·대기 후 다음 저장 때 순서대로 쓴다 /
기본 화주(A) 기록 모양은 그대로. 가상 데이터만, 실제 Supabase 쓰기 없음.
"""

import pytest

from app.a4_settings.engine.service import get_rules
from app.a4_settings.shippers import service as shippers
from app.a4_settings.versions import held, naming
from app.a4_settings.versions import service as versions
from app.a4_settings.versions.tests.test_version_view import (  # noqa: F401  (fixture 재사용)
    TOKEN,
    rules,
    supa,
)
from app.core.errors import AppError
from app.core.schema.history import HistoryRow
from app.core.storage import work_db


def _new(rules_dir, code: str = "TEST000000071") -> str:  # noqa: F811
    return shippers.create_shipper(code, "새봄 Kitchen (테스트)", rules_dir)["settings"][
        "shipper_id"
    ]


def _save(sid: str, rules_dir, changes: dict, keep_unset: bool = True) -> dict:  # noqa: F811
    """화면 저장과 같은 모양: 지금 값(미설정은 None) + 바꾼 값, 나머지 미설정 목록 → 설정 저장 → 버전 기록(라우터 순서)."""
    cur = shippers.get_shipper(sid, rules_dir)
    data = {**cur["settings"], **changes}
    unset = [k for k in cur["unset_keys"] if k not in changes] if keep_unset else []
    s = shippers.save_shipper_tracked(sid, data, rules_dir, unset)
    return versions.record_change(
        sid,
        s.before,
        s.after,
        s.previous_rules_since,
        TOKEN,
        "2026-12-09",
        before_unset=s.before_unset,
        after_unset=s.after_unset,
    )


def test_partial_save_is_recorded_with_no_result_marker(rules, supa):  # noqa: F811
    sid = _new(rules)
    start_unset = shippers.get_shipper(sid, rules)["unset_keys"]
    rec = _save(sid, rules, {"required_docs": ["CI"], "group_by_vessel": False})
    assert rec["status"] == versions.HELD and rec["no_result"] is True
    assert "결과물 없음" in rec["message"] and supa["gets"] == []  # 새 화주는 PC 보관(원격 아님)
    item = held.get(sid, rec["held_key"])
    # 첫 기간의 시작 = 등록 시각(시작일 미상 아님, 12/09)
    assert item["reasons"] == [held.NEW_SHIPPER] and item["started_at"]
    assert "시작일미상" not in rec["label"]
    # 끝난 기간 = 등록 직후(모두 미설정): 미설정 목록이 그대로, 값은 None(기본값으로 채우지 않음)
    assert item["rules"][versions.UNSET_RECORD_KEY] == sorted(start_unset)
    assert item["rules"]["required_docs"] is None and item["rules"]["group_by_vessel"] is None
    changed = {c["key"]: c for c in item["changed"]}
    assert changed["required_docs"]["after"] == ["CI"]
    assert changed["group_by_vessel"]["after"] is False  # '사용 안 함'은 미설정과 다른 값
    assert "required_docs" not in changed[versions.UNSET_RECORD_KEY]["after"]
    # 결과물: 가짜 행 없이 '결과물 없음' 표시와 개수 0
    assert item["snapshot"]["empty_reason"] == versions.NO_ROWS
    assert item["snapshot"]["history"] is None and item["snapshot"]["counts"]["rows"] == 0
    view = versions.held_view(sid, rec["held_key"])["version"]
    assert view["snapshot_note"] == naming.NOTE_NO_ROWS
    with pytest.raises(AppError) as e:  # 엑셀도 만들지 않는다(빈 표를 지어내지 않음)
        versions.held_xlsx(sid, rec["held_key"])
    assert e.value.code == versions.NO_HISTORY


def test_same_settings_or_memo_only_does_not_add_version(rules, supa):  # noqa: F811
    sid = _new(rules)
    _save(sid, rules, {"required_docs": ["CI"]})
    n = len(held.for_shipper(sid))
    assert _save(sid, rules, {"required_docs": ["CI"]})["status"] == versions.UNCHANGED
    assert _save(sid, rules, {"shipper_notes": "메모만"})["status"] == versions.UNCHANGED
    assert len(held.for_shipper(sid)) == n


def test_unset_to_explicit_default_is_a_change(rules, supa):  # noqa: F811
    """'표의 구분 칸'을 미설정 → '기본값 사용'(None)으로 정하면 값은 같은 None이어도 규칙이 바뀐 것."""
    sid = _new(rules)
    since0 = shippers.overrides.entry(sid).get("rules_since")
    rec = _save(sid, rules, {"history_diff_column": None})
    assert rec["status"] == versions.HELD
    assert rec["changed_keys"] == [versions.UNSET_RECORD_KEY]
    assert shippers.overrides.entry(sid).get("rules_since") != since0  # 새 규칙 기간 시작


def test_all_set_then_change_records_without_unset_list(rules, supa):  # noqa: F811
    sid = _new(rules)
    base = shippers.default(rules)
    rec = _save(
        sid, rules, {k: base.get(k) for k in shippers.get_shipper(sid, rules)["unset_keys"]}
    )
    assert rec["status"] == versions.HELD  # 마지막 미설정을 정한 저장도 기록
    assert shippers.get_shipper(sid, rules)["unset_keys"] == []
    rec2 = _save(sid, rules, {"color_check": not get_rules(sid, rules).color_check})
    assert rec2["status"] == versions.HELD and rec2["changed_keys"] == ["color_check"]
    item = held.get(sid, rec2["held_key"])
    assert (
        versions.UNSET_RECORD_KEY not in item["rules"]
    )  # 모두 정한 뒤의 기간에는 미설정 목록 없음


def test_rows_with_unset_settings_record_rules_and_mark_result_missing(rules, supa):  # noqa: F811
    """기존 이력 있음 + 일부 미설정(12/09): 버전 기록을 빠뜨리지 않는다. 규칙·미설정 목록은 남기고,
    결과물은 만들 수 없으니 비운 채 '결과물 미기록'과 이유·정할 항목·행 수를 남긴다(가짜 행·기본값 없음)."""
    sid = _new(rules)
    work_db.save_rows(
        [
            HistoryRow(row_id="u1", shipper_id=sid, model="RC-1", confirmed=True),
            HistoryRow(row_id="u2", shipper_id=sid, model="RC-2"),
        ]
    )
    rec = _save(sid, rules, {"required_docs": ["CI"]})
    assert rec["status"] == versions.HELD
    assert rec["result_missing"] == versions.SETTINGS_INCOMPLETE and rec["no_result"] is False
    assert "규칙만 보관됨" in rec["message"] and "결과물은 기록하지 못함" in rec["message"]
    assert "2행" in rec["message"] and "정할 항목" in rec["message"]
    assert "규칙·결과물 보관됨" not in rec["message"]  # 성공 문구만 보이지 않는다
    item = held.get(sid, rec["held_key"])
    assert versions.UNSET_RECORD_KEY in item["rules"]
    snap = item["snapshot"]
    assert snap["empty_reason"] == versions.SETTINGS_INCOMPLETE
    assert snap["history"] is None and snap["item_sheet"] is None
    assert snap["counts"]["not_recorded_rows"] == 2 and snap["counts"]["unconfirmed"] == 1
    assert snap["unset_labels"]  # 정할 항목(화면 이름) 목록
    note = versions.held_view(sid, rec["held_key"])["version"]["snapshot_note"]
    assert note.startswith("결과물 미기록") and "2행" in note
    with pytest.raises(AppError) as e:  # 빈 엑셀을 지어내지 않는다
        versions.held_xlsx(sid, rec["held_key"])
    assert e.value.code == versions.NO_HISTORY
    # 지금 보기도 실패가 아니라 같은 이유를 보인다
    v = versions.current_view(sid, _view(sid, rules), None)
    assert (
        v["status"] == versions.OK and v["snapshot"]["empty_reason"] == versions.SETTINGS_INCOMPLETE
    )
    assert "결과물은 기록하지 못함" in v["message"]
    # 행은 그대로(지우거나 바꾸지 않음)
    assert {r.row_id for r in work_db.list_rows(sid)} == {"u1", "u2"}


def test_rows_with_unset_then_all_set_records_normal_result(rules, supa):  # noqa: F811
    """미설정을 모두 정한 뒤의 다음 저장은 결과물이 정상으로 기록된다(미기록 표시 없음)."""
    sid = _new(rules)
    work_db.save_rows([HistoryRow(row_id="u1", shipper_id=sid, model="RC-1", confirmed=True)])
    base = shippers.default(rules)
    first = _save(
        sid, rules, {k: base.get(k) for k in shippers.get_shipper(sid, rules)["unset_keys"]}
    )
    # 결과물은 저장 직후(재계산 전)에 만든다 → 마지막 미설정을 정한 저장부터 결과물이 정상 기록된다
    assert first["status"] == versions.HELD and first["result_missing"] is None
    assert held.get(sid, first["held_key"])["snapshot"]["counts"]["rows"] == 1
    rec = _save(sid, rules, {"color_check": not get_rules(sid, rules).color_check})
    assert rec["status"] == versions.HELD and rec["result_missing"] is None
    snap = held.get(sid, rec["held_key"])["snapshot"]
    assert snap.get("empty_reason") is None and snap["counts"]["rows"] == 1


def test_result_missing_text_only_for_incomplete():
    assert versions.result_missing_text({"empty_reason": versions.NO_ROWS}) == ""
    assert versions.result_missing_text({"counts": {"rows": 3}}) == ""
    t = versions.result_missing_text(
        versions.incomplete_snapshot(True, 4, 2, ["받는 서류", "정렬 기준"])
    )
    assert "4행" in t and "받는 서류, 정렬 기준" in t


def _view(sid, rules_dir):  # noqa: F811
    from app.a4_settings.engine.service import view_rules

    return view_rules(sid, rules_dir)


def test_snapshot_read_error_records_rules_with_error_marker(rules, supa, monkeypatch):  # noqa: F811
    """결과물 조회 오류(12/09): 규칙 기록은 빠뜨리지 않고, 결과물은 비운 채 '조회 실패'와 오류 종류만 남긴다."""
    sid = _new(rules)

    def boom(*a, **k):
        raise RuntimeError("db read failed")

    monkeypatch.setattr("app.a3_judge.snapshot.service.snapshot", boom)
    rec = _save(sid, rules, {"required_docs": ["CI"]})
    assert rec["status"] == versions.HELD and rec["result_missing"] == versions.SNAPSHOT_ERROR
    assert "규칙만 보관됨" in rec["message"] and "조회 오류" in rec["message"]
    assert "규칙·결과물 보관됨" not in rec["message"]
    snap = held.get(sid, rec["held_key"])["snapshot"]
    assert snap["empty_reason"] == versions.SNAPSHOT_ERROR and snap["error"] == "RuntimeError"
    assert snap["history"] is None and "db read failed" not in str(snap)  # 오류 내용은 넣지 않음
    note = versions.held_view(sid, rec["held_key"])["version"]["snapshot_note"]
    assert note == naming.NOTE_SNAPSHOT_ERROR
    # 지금 보기는 기록이 아니라 조회라 그대로 실패로 알린다
    assert versions.current_view(sid, _view(sid, rules), None)["status"] == versions.SNAPSHOT_FAILED


@pytest.fixture
def no_pending():
    held._pending.clear()
    yield
    held._pending.clear()


def test_held_write_retries_short_failure(rules, supa, monkeypatch, no_pending):  # noqa: F811
    sid = _new(rules)
    real, fails = held._write_once, {"n": 2}

    def flaky(line):
        if fails["n"]:
            fails["n"] -= 1
            raise PermissionError("locked")
        real(line)

    monkeypatch.setattr(held, "_write_once", flaky)
    monkeypatch.setattr(held, "WRITE_WAIT_SECONDS", 0)
    rec = _save(sid, rules, {"required_docs": ["CI"]})
    assert rec["status"] == versions.HELD and len(held.for_shipper(sid)) == 1


def test_held_write_failure_is_pending_then_written_in_order(rules, supa, monkeypatch, no_pending):  # noqa: F811
    """끝내 못 쓰면 '기록 못 함(대기 중)'으로 알리고, 다음 저장 때 대기분부터 순서대로 쓴다."""
    sid = _new(rules)
    real = held._write_once
    monkeypatch.setattr(held, "WRITE_WAIT_SECONDS", 0)

    def broken(line):
        raise OSError("disk")

    monkeypatch.setattr(held, "_write_once", broken)
    rec = _save(sid, rules, {"required_docs": ["CI"]})
    assert rec["status"] == versions.FAILED and rec["pending"] == 1
    assert rec["pending_kept"] is True and "다시 켜도 유지" in rec["message"]
    assert "기록하지 못했습니다" in rec["message"]
    assert held.for_shipper(sid) == [] and len(held.pending()) == 1
    held._pending.clear()  # 재시작 흉내: 메모리는 비어도 대기 파일에 남는다
    assert len(held.pending()) == 1
    rec2 = _save(sid, rules, {"group_by_vessel": False})  # 아직 못 씀 → 뒤에 줄 선다
    assert rec2["status"] == versions.FAILED and rec2["pending"] == 2
    monkeypatch.setattr(held, "_write_once", real)
    rec3 = _save(sid, rules, {"group_by_maker": False})  # 쓰기 회복 → 대기 2건 먼저, 그다음 새 기록
    assert rec3["status"] == versions.HELD and held.pending() == []
    order = [
        [c["key"] for c in x["changed"] if c["key"] != versions.UNSET_RECORD_KEY]
        for x in held.read_all()
        if x["shipper_id"] == sid
    ]
    assert order == [["required_docs"], ["group_by_vessel"], ["group_by_maker"]]


def test_pending_written_on_unchanged_save(rules, supa, monkeypatch, no_pending):  # noqa: F811
    sid = _new(rules)
    real = held._write_once
    monkeypatch.setattr(held, "WRITE_WAIT_SECONDS", 0)
    monkeypatch.setattr(held, "_write_once", lambda line: (_ for _ in ()).throw(OSError("disk")))
    _save(sid, rules, {"required_docs": ["CI"]})
    monkeypatch.setattr(held, "_write_once", real)
    assert _save(sid, rules, {"required_docs": ["CI"]})["status"] == versions.UNCHANGED
    assert held.pending() == [] and len(held.for_shipper(sid)) == 1


def test_current_view_of_new_shipper_without_rows(rules, supa):  # noqa: F811
    sid = _new(rules)
    v = versions.current_view(sid, _view(sid, rules), None)
    assert v["status"] == versions.OK and v["snapshot"]["empty_reason"] == versions.NO_ROWS
    assert v["snapshot_note"] == naming.NOTE_NO_ROWS


def test_core_shipper_record_shape_unchanged(rules):  # noqa: F811
    r = versions.rules_of(get_rules("A", rules))
    assert versions.UNSET_RECORD_KEY not in r
    assert versions.rules_of(get_rules("A", rules), ()) == r


def test_pending_only_in_memory_when_pending_file_fails_too(rules, supa, monkeypatch, no_pending):  # noqa: F811
    """보관 파일·대기 파일 모두 못 쓰면 메모리에만 두고 '끄면 사라짐'을 알린다(완료로 보이지 않음)."""
    sid = _new(rules)
    real = held._append_once
    monkeypatch.setattr(held, "WRITE_WAIT_SECONDS", 0)

    def broken(path, line):
        raise OSError("disk")

    monkeypatch.setattr(held, "_append_once", broken)
    rec = _save(sid, rules, {"required_docs": ["CI"]})
    assert rec["status"] == versions.FAILED and rec["pending_kept"] is False
    assert "사라집니다" in rec["message"] and len(held._pending) == 1
    monkeypatch.setattr(held, "_append_once", real)
    rec2 = _save(sid, rules, {"group_by_vessel": False})
    assert rec2["status"] == versions.HELD and held.pending() == []
    assert len(held.for_shipper(sid)) == 2
