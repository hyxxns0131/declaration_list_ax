"""처리완료·선적 건 폴더 시험 공통: 임시 DATA_DIR·가짜 접수 폴더 설정(env)을 test_archive_move에서 함께 쓴다."""

from app.a1_history.archive.tests.test_archive_move import env  # noqa: F401
