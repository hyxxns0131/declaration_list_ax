"""찾은 모델 자료 폴더 위치 기억(12/08 LSY)."""

from app.a3_judge.model_docs import photo_memory


def test_remember_and_recall_folder(tmp_path, monkeypatch):
    from app.core.config import get_settings

    monkeypatch.setattr(type(get_settings()), "data_path", property(lambda self: tmp_path))
    assert photo_memory.recall_folder("B", "M1|202300044029") is None
    where = {"id": "f1", "name": "202300044029", "base": "B사/자료", "basis": "record"}
    photo_memory.remember_folder("B", "M1|202300044029", where)
    assert photo_memory.recall_folder("B", "m1|202300044029") == where
    # 고른 파일 기억과 섞이지 않는다
    photo_memory.toggle("B", "M1", "file9", True)
    assert photo_memory.recall("B", "M1") == ["file9"]
    assert photo_memory.recall_folder("B", "M1|202300044029") == where
