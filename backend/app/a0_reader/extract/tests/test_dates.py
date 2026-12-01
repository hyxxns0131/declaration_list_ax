"""날짜 칸에서 날짜만 꺼내기(12/01: B/L 선적일에 주소 문장이 섞여 들어옴). 가상 값만."""

from app.a0_reader.extract.grid_parse import date_only


def test_date_after_on_board_in_address_sentence():
    assert date_only("Klong Ton Nua,Wattana, Bangkok ON: 05/11/2026") == ("2026-11-05", True)
    assert date_only("SHIPPED ON BOARD DATE: 13 NOV 2026") == ("2026-11-13", False)


def test_unambiguous_and_iso_dates():
    assert date_only("2026-11-06") == ("2026-11-06", False)
    assert date_only("25/11/2026") == ("2026-11-25", False)  # 일이 12보다 큼
    assert date_only("11/25/2026") == ("2026-11-25", False)  # 월/일
    assert date_only("Nov 4, 2026") == ("2026-11-04", False)
    assert date_only("06/06/2026") == ("2026-06-06", False)  # 일·월이 같으면 추정 아님


def test_no_date_gives_empty():
    assert date_only("Bangkok, Thailand") == ("", False)
    assert date_only("") == ("", False)
