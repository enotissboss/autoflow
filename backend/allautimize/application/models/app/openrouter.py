"""What OpenRouter tells about a key and its models (between the client, the cache and services)."""

from allautimize.core.models.base import BaseModel

__all__ = ["OpenRouterKey", "OpenRouterCredits", "OpenRouterModel"]


class OpenRouterKey(BaseModel):
    """``GET /key``: spending of the key, dollars.

    Attributes:
        label: Name of the key in OpenRouter (masked by OpenRouter).
        usage: Spent with the key all the time.
        usage_daily: Spent today (UTC).
        usage_weekly: Spent this week (UTC, from Monday).
        usage_monthly: Spent this month (UTC).
        limit: Spending limit of the key, ``None`` — no limit.
        limit_remaining: What is left of the limit, ``None`` — no limit.
        limit_reset: How the limit resets (daily, weekly, monthly), ``None`` — never.
        is_free_tier: The account never paid: only free models.
    """

    label: str = ""
    usage: float = 0.0
    usage_daily: float | None = None
    usage_weekly: float | None = None
    usage_monthly: float | None = None
    limit: float | None = None
    limit_remaining: float | None = None
    limit_reset: str | None = None
    is_free_tier: bool = False


class OpenRouterCredits(BaseModel):
    """``GET /credits``: the account balance, dollars."""

    total_credits: float
    total_usage: float

    @property
    def balance(self) -> float:
        """Money left on the account."""
        return self.total_credits - self.total_usage


class OpenRouterModel(BaseModel):
    """A model of the catalog ``GET /models``.

    Attributes:
        id: Id for requests, e.g. ``openai/gpt-4o-mini``.
        name: Name for people.
        prompt_price: Dollars per 1M tokens of the request, ``None`` — unknown (varies).
        completion_price: Dollars per 1M tokens of the answer, ``None`` — unknown.
        image_input: The model looks at images.
        context_length: Longest context, tokens.
    """

    id: str
    name: str
    prompt_price: float | None = None
    completion_price: float | None = None
    image_input: bool = False
    context_length: int | None = None
