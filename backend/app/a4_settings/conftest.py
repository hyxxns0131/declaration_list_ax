"""A4 테스트 공통 격리. 담당: JUJ (팀 협의 11/30: 화면 저장 값은 DATA_DIR)

모든 A4 테스트가 자동으로 임시 폴더를 쓴다. 실제 사용자 DATA_DIR(화주 설정·등록부·삭제 백업)과 DB를 읽거나 바꾸지 않는다.
- DATA_DIR·LOCAL_DB_PATH → tmp_path 아래 (각 테스트 fixture가 다시 바꿔도 그쪽이 우선)
- GOOGLE_TOKEN_FILE → 없는 임시 파일 (실제 token.json을 읽거나 갱신하지 않음)
- 설정 캐시(get_settings)는 앞뒤로 비운다
"""

import pytest


@pytest.fixture(autouse=True)
def _isolate_a4_data(tmp_path, monkeypatch):
    from app.core.config import get_settings
    from app.core.storage import local_db

    root = tmp_path / "_a4_isolated"
    monkeypatch.setenv("DATA_DIR", str(root / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(root / "app.db"))
    monkeypatch.setenv("GOOGLE_TOKEN_FILE", str(root / "no-token.json"))
    get_settings.cache_clear()
    local_db.migrate()
    yield
    get_settings.cache_clear()
