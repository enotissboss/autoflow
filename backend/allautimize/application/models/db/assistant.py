"""Rows of the ``assistant_messages`` table: chat of «Помощь ИИ» (ТЗ «удобство», п. 6)."""

from datetime import datetime
from typing import Any, Literal

from allautimize.core.models.base import BaseModel

__all__ = ["AssistantMessage"]


class AssistantMessage(BaseModel):
    """One message of the chat of a person about an automation.

    Attributes:
        role: ``user`` — question, ``assistant`` — answer of the AI.
        graph: Proposed schema (checked by the server), only in answers.
        attachments: Names of attached files, only in questions.
        cost: Dollars of the answer; ``None`` — OpenRouter did not say.
    """

    id: int
    role: Literal["user", "assistant"]
    content: str
    graph: dict[str, Any] | None = None
    attachments: list[str] = []
    cost: float | None = None
    created_at: datetime
