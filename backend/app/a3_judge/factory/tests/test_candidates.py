def test_site_names_order():
    from app.a3_judge.factory.candidates import SITE_MAX_TRIES, _site_names

    names = _site_names("ABC Ceramics Co., Ltd.")
    assert names[0] == "ABC Ceramics Co., Ltd."
    assert names[1] == "ABC Ceramics Co.,Ltd."  # 띄어쓰기
    assert "ABC Ceramics Co., Ltd" in names  # 끝 점 없음
    assert len(names) <= SITE_MAX_TRIES and len(names) == len(set(names))
