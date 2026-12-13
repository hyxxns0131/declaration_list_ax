from datetime import date

from app.a3_judge.item_sheet.google_book import book_title, tab_title


def test_titles():
    assert (
        book_title("B", [2, 6, 9], date(2026, 12, 9)) == "품목사항_B사_20261209_신고건 2·6·9 (3건)"
    )
    assert tab_title(2, "모선명:ABC", "F1") == "신고건2_ABC_F1"
    assert tab_title(3) == "신고건3"
