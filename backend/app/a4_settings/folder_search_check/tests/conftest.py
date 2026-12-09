"""검색 확인 시험 공통: 시험마다 가짜 드라이브가 달라서 LSY 자료 목록 기억(model_docs, 12/09)을 비운다."""

import pytest

from app.a3_judge.model_docs import service as model_docs


@pytest.fixture(autouse=True)
def _clear_docs_cache():
    model_docs._DOCS_CACHE.clear()
    yield
    model_docs._DOCS_CACHE.clear()
