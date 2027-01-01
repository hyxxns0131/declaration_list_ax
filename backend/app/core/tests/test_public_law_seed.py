"""Supabase 없이도 exe에 넣은 공전 원문에서 재질 구분 표를 읽는다."""

import shutil
from pathlib import Path

from app.a3_judge.spec_class import law_table
from app.core.config import get_settings
from app.core.storage import public_db

SEED = Path(__file__).resolve().parents[4] / "exe_build" / "seed" / "public_law.json"


def test_spec_table_from_local_law(monkeypatch, tmp_path):
    s = get_settings()
    monkeypatch.setattr(s, "data_dir", str(tmp_path))
    monkeypatch.setattr(s, "supabase_url", "")
    monkeypatch.setattr(law_table, "_CACHE", {})
    assert public_db.select_public("law_documents") == []  # 파일이 없으면 예전 그대로
    shutil.copy(SEED, tmp_path / "public_law.json")
    table = law_table.law_spec_table()
    assert "제2026-72호" in table["_source"]
    assert {"유리제", "도자기제"} <= set(table)
    assert law_table.spec_options(table)
