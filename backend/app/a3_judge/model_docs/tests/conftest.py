import pytest

from app.a3_judge.model_docs import service


@pytest.fixture(autouse=True)
def _clear_docs_cache():
    """시험마다 가짜 드라이브가 달라서 자료 목록 기억(12/09)을 비운다."""
    service._DOCS_CACHE.clear()
    yield
    service._DOCS_CACHE.clear()
