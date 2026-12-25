"""Служебные ручки API: состояние сервиса и его подключений."""

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Response, status

from allautimize.application.models.api.system import Health, HealthStatus, Liveness
from allautimize.application.services.health import HealthService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1/system",
    tags=["System"],
    route_class=RequestIDRoute,
)


@router.get(
    "/health",
    response_model=Health,
    operation_id="getHealth",
    summary="Состояние API и его подключений",
    responses={
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": Health,
            "description": "Хотя бы одно подключение недоступно",
        },
    },
)
@inject
async def health(service: FromDishka[HealthService], response: Response) -> Health:
    """Проверить Postgres, Redis и RabbitMQ.

    Returns:
        200 и ``status: ok``, если всё доступно, иначе 503 и ``status: unavailable``.
    """
    result = await service.get_health()
    if result.status != HealthStatus.OK:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@router.get(
    "/live",
    response_model=Liveness,
    operation_id="getLiveness",
    summary="Процесс API жив (без проверки подключений)",
)
async def live() -> Liveness:
    """Лёгкая проверка для docker healthcheck: не ходит в Postgres, Redis и RabbitMQ.

    Полная проверка подключений — ``/health``, её вызывают реже (мониторинг).
    """
    return Liveness(status=HealthStatus.OK)
