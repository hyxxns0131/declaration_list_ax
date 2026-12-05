"""식약처 키가 없어도 탭 2 등록 해외제조업소로 공장 찾기(12/04)."""

from app.a2_registry.factory_codes.models import FactoryCode
from app.a3_judge.factory import candidates
from app.core.mfds import MfdsError


def test_no_key_uses_registered_factories(monkeypatch):
    def no_key(_name: str):
        raise MfdsError("식약처 API 키가 없습니다")

    monkeypatch.setattr(candidates, "factories", no_key)
    monkeypatch.setattr(
        "app.a2_registry.factory_codes.service.list_factories",
        lambda: [
            FactoryCode(code="THAB1234", name="Sample Maker Co., Ltd.", address="1 Road"),
            FactoryCode(code="CNZZ0001", name="Other Factory", address=""),
        ],
    )
    facs, src = candidates.lookup("SAMPLE MAKER CO.,LTD.")
    assert src == "registry"
    assert [f["code"] for f in facs] == ["THAB1234"]
