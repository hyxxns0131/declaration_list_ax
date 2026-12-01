"""못 읽은 칸 알림(12/01): 서류에 원래 잘 없는 칸은 알리지 않고, B/L 번호는 B/L 파일 이름에서도 찾는다.
선적 건 카드는 '서류끼리 다른 값'과 '못 읽은 칸'을 나눠 알린다. 가상 값만."""

from app.a0_reader import shipments
from app.a0_reader.extract.service import NOT_EXPECTED, bl_from_filename


def test_bl_number_from_bl_file_name():
    assert bl_from_filename("VBLGZ2611010HB.pdf") == "VBLGZ2611010"
    assert bl_from_filename("SUR--VBLGZ2610040HB.pdf") == "VBLGZ2610040"
    assert bl_from_filename("final BL.pdf") == ""
    assert bl_from_filename("VBLA1234567 VBLB7654321.pdf") == ""  # 여러 개면 고르지 않음


def test_ci_pl_without_bl_number_are_not_flagged():
    assert ("CI", "bl_no") in NOT_EXPECTED and ("PL", "bl_no") in NOT_EXPECTED
    assert ("BL", "bl_no") not in NOT_EXPECTED


def _g(states: dict, conflicts: int = 0) -> dict:
    return {
        "bl_no": "VBL1",
        "doc_states": states,
        "required": ["CI", "PL", "BL"],
        "conflict_rows": conflicts,
    }


def test_next_step_separates_conflicts_from_missing_fields():
    ok = {"CI": "ok", "PL": "ok", "BL": "ok"}
    assert shipments._next(_g(ok)) == "done"  # ③에서 볼 행 확인(제조사 등)만 있으면 ① 할 일은 끝
    assert shipments._next(_g({**ok, "BL": "check"})) == "read_check"
    assert shipments._next(_g({**ok, "BL": "check"}, conflicts=2)) == "review"
