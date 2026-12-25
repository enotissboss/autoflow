"""Rows of the ``ai_usage`` table: what AI answers of the «Запрос к ИИ» block cost."""

from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = ["AddAiUsageCommand", "AutomationAiUsage"]


class AddAiUsageCommand(BaseModel):
    """One answer of a model paid with the OpenRouter key of a credential."""

    owner_id: UUID
    credential_id: UUID
    automation_id: UUID
    execution_id: UUID
    node_id: str
    model: str
    tokens: int
    #: float | None: dollars; ``None`` — OpenRouter did not say.
    cost: float | None
    is_test: bool


class AutomationAiUsage(BaseModel):
    """Spending of one automation with a credential over a period."""

    automation_id: UUID
    #: str: name of the automation; empty if it was deleted.
    automation_name: str
    requests: int
    tokens: int
    cost: float
