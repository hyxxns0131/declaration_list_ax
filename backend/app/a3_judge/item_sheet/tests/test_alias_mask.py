"""12/01: 드라이브 시트·검토용 엑셀로 나가는 화주명은 별칭(A사·B사)으로만. 가상 이름만 쓴다."""

from app.a3_judge.item_sheet import alias_mask


def test_names_become_alias_and_contacts_hidden(monkeypatch):
    monkeypatch.setattr(
        alias_mask,
        "load_names",
        lambda: {"A": ["가상화주전자", "VIRTUAL OWNER CO"], "*": ["공통가상상사"]},
    )
    out = alias_mask.alias_values(
        [
            [
                "가상화주전자 밥솥 VIRTUAL OWNER CO., LTD",
                "공통가상상사 납품",
                "TEL 02-1234-5678",
                "A기업 메모",
                3,
            ]
        ]
    )[0]
    assert out[0] == "A사 밥솥 A사., LTD"
    assert out[1] == "[화주] 납품"
    assert "1234" not in out[2]
    assert out[3] == "A사 메모"
    assert out[4] == 3  # 숫자는 그대로


def test_maker_name_not_touched(monkeypatch):
    monkeypatch.setattr(alias_mask, "load_names", lambda: {"A": ["가상화주전자"]})
    assert (
        alias_mask.alias_text("VIRTUAL APPLIANCE FACTORY CO., LTD.")
        == "VIRTUAL APPLIANCE FACTORY CO., LTD."
    )
