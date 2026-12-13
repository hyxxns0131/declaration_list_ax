"""해외제조업소 코드 갱신 API (A2-5). a2_registry 영역 라우터에 포함된다. 담당: KHS(12/04까지 YHS)

GET /registry/factories?within_days=, PATCH /registry/factories/{code}
"""

from fastapi import APIRouter

from app.a2_registry.factory_codes import service
from app.a2_registry.factory_codes.models import ExpiresPatch, FactoryCode, FactoryPatch

router = APIRouter()


@router.get("/factories")
def list_factories(
    within_days: int | None = None, shipper_id: str | None = None
) -> list[FactoryCode]:
    return service.list_factories(within_days, shipper_id=shipper_id)


@router.get("/factories/missing")
def missing_codes(shipper_id: str) -> list[dict]:
    """검역이력에서 업소코드를 못 찾은 제조사 이름(12/04)."""
    return service.missing_codes(shipper_id)


@router.post("/factories/refresh")
def refresh_factories() -> dict:
    """등록일 빈 코드를 식약처 사이트에서 채우기(google-test 전용)."""
    return service.refresh_from_mfds()


@router.get("/factories/search")
def search_factories(name: str) -> list[dict]:
    """업소명으로 수입식품정보마루 찾기(코드를 잘못 가져온 경우, 12/04)."""
    return service.search_site(name)


@router.patch("/factories/{code}/expires")
def patch_expires(code: str, body: ExpiresPatch) -> FactoryCode:
    return service.set_expires(code, body.expires_on, body.name)


@router.patch("/factories/{code}")
def patch_factory(code: str, body: FactoryPatch) -> FactoryCode:
    return service.update_registered_on(code, body.registered_on)
