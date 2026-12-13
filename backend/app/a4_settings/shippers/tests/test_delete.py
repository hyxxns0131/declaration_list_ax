"""화주 삭제: 저장소 rules 파일은 그대로, DATA_DIR에 삭제 표시 + 백업 복사, 기본 화주 A·B 거절, 없는 화주 404.
가상 화주만 쓴다. 임시 rules 폴더·임시 DATA_DIR만 쓴다(팀 협의 11/30)."""

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from app.a4_settings.engine.service import RULES_DIR
from app.a4_settings.shippers import overrides, service
from app.core.errors import AppError


def _hashes(root: Path) -> dict[str, str]:
    """폴더 안 모든 파일의 sha256(상대 경로 → 해시). 파일이 생기거나 지워지거나 바뀌면 달라진다."""
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture()
def rules(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("LOCAL_DB_PATH", str(tmp_path / "t.db"))
    from app.core.config import get_settings
    from app.core.storage import local_db

    get_settings.cache_clear()
    local_db.migrate()
    d = tmp_path / "rules"
    (d / "shippers").mkdir(parents=True)
    for name in ("catalog.json", "default.json", "customs_code.json"):
        shutil.copy(RULES_DIR / name, d / name)
    for sid in ("A", "B"):
        (d / "shippers" / f"{sid}.json").write_text(
            json.dumps({"shipper_id": sid, "display_name": f"{sid}사"}), encoding="utf-8"
        )
    yield d
    get_settings.cache_clear()


def test_delete_marks_and_backs_up(rules, tmp_path):
    repo_before = _hashes(RULES_DIR)
    rules_before = _hashes(rules)
    sid = service.create_shipper("TEST000000003", "Z", rules)["settings"]["shipper_id"]
    assert _hashes(rules) == rules_before  # 신규 등록이 rules 폴더에 파일을 만들지 않음
    assert [s["shipper_id"] for s in service.list_shippers(rules)] == ["A", "B", sid]

    out = service.delete_shipper(sid, rules)

    assert out["ok"] is True and out["shipper_id"] == sid
    assert _hashes(rules) == rules_before  # 삭제가 rules 폴더 파일을 지우거나 옮기지 않음
    assert _hashes(RULES_DIR) == repo_before  # 실제 저장소 rules 폴더도 그대로
    assert not (rules / "shippers" / f"{sid}.json").exists()
    backup = tmp_path / "data" / "deleted_shippers" / out["backup"]
    assert backup.exists()
    body = json.loads(backup.read_text(encoding="utf-8"))
    assert body["shipper_id"] == sid
    assert body["settings"]["created"] is True and body["settings"]["display_name"] == "C사"  # 화면 이름은 화주명(Z), 내부 가명은 자동(C)
    assert overrides.entry(sid)["deleted"] is True
    # 삭제된 화주는 목록·조회에 다시 나타나지 않는다(설정 캐시를 비워 재실행처럼 다시 읽어도)
    from app.core.config import get_settings

    get_settings.cache_clear()
    assert [s["shipper_id"] for s in service.list_shippers(rules)] == ["A", "B"]
    assert service.exists(sid, rules) is False
    with pytest.raises(AppError) as e:
        service.get_shipper(sid, rules)
    assert e.value.status == 404
    with pytest.raises(AppError) as e:
        service.delete_shipper(sid, rules)  # 두 번 삭제하면 404
    assert e.value.status == 404


@pytest.mark.parametrize("sid", ["A", "B", "a"])
def test_default_shippers_refused(rules, sid):
    rules_before = _hashes(rules)
    with pytest.raises(AppError) as e:
        service.delete_shipper(sid, rules)
    assert e.value.status == 409
    assert (rules / "shippers" / f"{sid.upper()}.json").exists()
    assert _hashes(rules) == rules_before
    assert overrides.deleted_ids() == set()  # 삭제 표시도 생기지 않음
    assert sid.upper() in [s["shipper_id"] for s in service.list_shippers(rules)]


def test_unknown_404(rules):
    with pytest.raises(AppError) as e:
        service.delete_shipper("NOPE", rules)
    assert e.value.status == 404
