def test_site_names_try_spacing():
    from app.a3_judge.factory.candidates import _site_names

    names = _site_names("ABC Ceramics Co., Ltd.")
    assert names[0] == "ABC Ceramics Co., Ltd."
    assert "ABC CERAMICS CO.,LTD." in names
    assert "ABCCERAMICS" in names
    assert "ABCCERAMICSCO.,LTD." in names
    assert len(names) == len(set(names))
