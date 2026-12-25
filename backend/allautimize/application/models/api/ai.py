"""AI API models (contract schemas ``AiSpending``, ``AiModel``…, v0.9). The key is never in them."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import Field

from allautimize.core.models.base import BaseModel

__all__ = [
    "AiKeyUsage",
    "AiCredits",
    "AutomationAiSpending",
    "AiSpending",
    "AiModel",
    "AssistantMessage",
]


class AiKeyUsage(BaseModel):
    """Contract schema ``AiKeyUsage``: ``GET /key`` of OpenRouter, dollars."""

    label: str = Field(description="Название ключа в OpenRouter (замаскировано OpenRouter)")
    usage: float = Field(description="Потрачено ключом за всё время")
    usage_daily: float | None = Field(description="Сегодня (UTC)")
    usage_weekly: float | None = Field(description="За неделю (UTC, с понедельника)")
    usage_monthly: float | None = Field(description="За месяц (UTC)")
    limit: float | None = Field(description="Лимит расходов ключа; null — без лимита")
    limit_remaining: float | None = Field(description="Остаток лимита; null — без лимита")
    limit_reset: str | None = Field(description="Сброс лимита: daily/weekly/monthly; null — нет")
    is_free_tier: bool = Field(description="Аккаунт ни разу не пополнялся")


class AiCredits(BaseModel):
    """Contract schema ``AiCredits``: balance of the OpenRouter account, dollars."""

    total_credits: float
    total_usage: float
    balance: float


class AutomationAiSpending(BaseModel):
    """Contract schema ``AutomationAiSpending``."""

    automation_id: UUID
    automation_name: str = Field(description="Пусто, если автоматизация удалена")
    requests: int
    tokens: int
    cost: float = Field(description="Доллары")


class AiSpending(BaseModel):
    """Contract schema ``AiSpending``: spending of an OpenRouter credential."""

    key: AiKeyUsage | None = Field(description="null — OpenRouter не ответил или не принял ключ")
    credits: AiCredits | None = Field(description="null — ключ не может видеть баланс")
    error: str | None = Field(description="Почему данных OpenRouter нет — текст для пользователя")
    fetched_at: datetime = Field(description="Когда спрашивали OpenRouter (кэш несколько минут)")
    month_start: datetime = Field(description="Начало месяца расходов автоматизаций (UTC)")
    automations_total: float = Field(description="Потрачено автоматизациями за месяц, $")
    automations_requests: int = Field(description="Запросов к ИИ за месяц")
    automations: list[AutomationAiSpending]


class AiModel(BaseModel):
    """Contract schema ``AiModel``: a model of OpenRouter."""

    id: str
    name: str
    prompt_price: float | None = Field(description="$ за 1M токенов запроса; null — неизвестно")
    completion_price: float | None = Field(description="$ за 1M токенов ответа; null — неизвестно")
    image_input: bool = Field(description="Модель понимает изображения")
    context_length: int | None


class AssistantMessage(BaseModel):
    """Contract schema ``AssistantMessage``: one message of the chat of «Помощь ИИ»."""

    id: int
    role: str = Field(description="user — вопрос, assistant — ответ ИИ")
    content: str
    graph: dict[str, Any] | None = Field(
        default=None, description="Предложенная схема (проверена сервером)"
    )
    attachments: list[str] = Field(default_factory=list, description="Имена приложенных файлов")
    cost: float | None = Field(default=None, description="Стоимость ответа, $")
    created_at: datetime
