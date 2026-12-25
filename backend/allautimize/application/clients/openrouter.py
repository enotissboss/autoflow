"""OpenRouter: chat completions of the «Запрос к ИИ» block (stage 12), spending of keys, models.

The key is of the user (credential «OpenRouter») and is never logged. Photos go as base64 data URLs:
links of Telegram files contain the bot token and are never sent outside.
"""

import base64
import json
from collections.abc import AsyncIterator
from typing import Any

import httpx

from allautimize.application.blocks.base import AiReply, FatalError, RetryableError
from allautimize.application.models.app.openrouter import (
    OpenRouterCredits,
    OpenRouterKey,
    OpenRouterModel,
)
from allautimize.core.settings import settings

__all__ = ["OpenRouterClient", "INFO_TIMEOUT", "data_url"]

#: float: Timeout of the requests about a key and models, seconds.
INFO_TIMEOUT = 15.0
#: int: Prices of the catalog are per token; the site shows them per 1M tokens.
_PER_MILLION = 1_000_000


class OpenRouterClient:
    """OpenAI-compatible chat completions of OpenRouter. ``Scope.APP``: one HTTP client."""

    def __init__(self, http: httpx.AsyncClient) -> None:
        """Init.

        Args:
            http: HTTP client of the process.
        """
        self._http = http

    async def complete(
        self,
        api_key: str,
        model: str,
        system: str,
        prompt: str,
        image: bytes | list[bytes] | None = None,
    ) -> AiReply:
        """Ask a model.

        Args:
            api_key: OpenRouter key of the user.
            model: Model id of OpenRouter.
            system: System instruction (empty — none).
            prompt: Request of the user.
            image: Photo (JPEG, PNG, WebP) or photos to look at, or ``None``.

        Raises:
            FatalError: The key or the request is rejected, no money.
            RetryableError: OpenRouter or the model is unavailable or asks to wait.
        """
        content: str | list[dict[str, Any]] = prompt
        images = [image] if isinstance(image, bytes) else list(image or [])
        if images:
            content = [{"type": "text", "text": prompt}] + [
                {"type": "image_url", "image_url": {"url": data_url(data)}} for data in images
            ]
        messages: list[dict[str, Any]] = [{"role": "user", "content": content}]
        if system.strip():
            messages.insert(0, {"role": "system", "content": system})
        try:
            response = await self._http.post(
                f"{self._base()}/chat/completions",
                headers={
                    "Authorization": f"Bearer {api_key}",
                    "X-Title": "AutoFlow",
                },
                json={
                    "model": model,
                    "messages": messages,
                    "max_tokens": settings.OPENROUTER.MAX_TOKENS,
                    # Usage accounting: the answer tells its cost (usage.cost, credits = dollars).
                    "usage": {"include": True},
                },
                timeout=settings.OPENROUTER.TIMEOUT,
            )
        except httpx.TimeoutException as error:
            raise RetryableError("ИИ не ответил вовремя") from error
        except httpx.HTTPError as error:
            raise RetryableError("OpenRouter недоступен") from error
        if not response.is_success:
            raise self._error(response)
        body = response.json()
        try:
            text = str(body["choices"][0]["message"]["content"] or "")
        except (KeyError, IndexError, TypeError) as error:
            raise FatalError("ИИ вернул пустой ответ") from error
        usage = body.get("usage") or {}
        return AiReply(
            text=text.strip(),
            model=str(body.get("model") or model),
            tokens=int(usage.get("total_tokens") or 0),
            cost=_number(usage.get("cost")),
        )

    async def stream_chat(
        self, api_key: str, model: str, messages: list[dict[str, Any]], max_tokens: int
    ) -> AsyncIterator[tuple[str, Any]]:
        """Ответ модели по кусочкам («Помощь ИИ»).

        Yields:
            ``("delta", текст)``… и в конце ``("usage", AiReply)``.

        Raises:
            FatalError: The key or the request is rejected, no money.
            RetryableError: OpenRouter or the model is unavailable or asks to wait.
        """
        payload = {
            "model": model,
            "messages": messages,
            "max_tokens": max_tokens,
            "stream": True,
            "usage": {"include": True},
        }
        headers = {"Authorization": f"Bearer {api_key}", "X-Title": "AutoFlow"}
        text, used_model, tokens, cost = "", model, 0, None
        try:
            async with self._http.stream(
                "POST",
                f"{self._base()}/chat/completions",
                headers=headers,
                json=payload,
                timeout=httpx.Timeout(settings.OPENROUTER.TIMEOUT, read=180),
            ) as response:
                if not response.is_success:
                    await response.aread()
                    raise self._error(response)
                async for line in response.aiter_lines():
                    chunk = _sse_chunk(line)
                    if chunk is None:
                        continue
                    if not chunk:
                        break
                    used_model = str(chunk.get("model") or used_model)
                    delta = "".join(
                        (choice.get("delta") or {}).get("content") or ""
                        for choice in chunk.get("choices") or []
                    )
                    if delta:
                        text += delta
                        yield "delta", delta
                    usage = chunk.get("usage")
                    if usage:
                        tokens = int(usage.get("total_tokens") or 0)
                        cost = _number(usage.get("cost"))
        except httpx.TimeoutException as error:
            raise RetryableError("ИИ не ответил вовремя") from error
        except httpx.HTTPError as error:
            raise RetryableError("OpenRouter недоступен") from error
        yield "usage", AiReply(text=text.strip(), model=used_model, tokens=tokens, cost=cost)

    async def key_info(self, api_key: str) -> OpenRouterKey:
        """``GET /key``: spending and limit of the key.

        Raises:
            FatalError: OpenRouter does not accept the key.
            RetryableError: OpenRouter is unavailable.
        """
        data = await self._get_data("/key", api_key)
        if not isinstance(data, dict):
            raise RetryableError("OpenRouter вернул непонятный ответ")
        return OpenRouterKey(
            label=str(data.get("label") or ""),
            usage=_number(data.get("usage")) or 0.0,
            usage_daily=_number(data.get("usage_daily")),
            usage_weekly=_number(data.get("usage_weekly")),
            usage_monthly=_number(data.get("usage_monthly")),
            limit=_number(data.get("limit")),
            limit_remaining=_number(data.get("limit_remaining")),
            limit_reset=str(data["limit_reset"]) if data.get("limit_reset") else None,
            is_free_tier=bool(data.get("is_free_tier")),
        )

    async def credits(self, api_key: str) -> OpenRouterCredits | None:
        """``GET /credits``: balance of the account.

        Returns:
            ``None`` if the key may not see the balance (OpenRouter answers 401/403).

        Raises:
            RetryableError: OpenRouter is unavailable.
        """
        try:
            data = await self._get_data("/credits", api_key)
        except FatalError:
            return None
        if not isinstance(data, dict):
            return None
        total_credits = _number(data.get("total_credits"))
        total_usage = _number(data.get("total_usage"))
        if total_credits is None or total_usage is None:
            return None
        return OpenRouterCredits(total_credits=total_credits, total_usage=total_usage)

    async def models(self) -> list[OpenRouterModel]:
        """``GET /models``: all models of OpenRouter (the catalog is public, no key).

        Raises:
            RetryableError: OpenRouter is unavailable.
        """
        try:
            data = await self._get_data("/models", None)
        except FatalError as error:
            raise RetryableError("OpenRouter не отдал список моделей") from error
        if not isinstance(data, list):
            raise RetryableError("OpenRouter вернул непонятный список моделей")
        models: list[OpenRouterModel] = []
        for item in data:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            pricing = item.get("pricing") or {}
            modalities = (item.get("architecture") or {}).get("input_modalities") or []
            context = item.get("context_length")
            models.append(
                OpenRouterModel(
                    id=str(item["id"]),
                    name=str(item.get("name") or item["id"]),
                    prompt_price=_per_million(pricing.get("prompt")),
                    completion_price=_per_million(pricing.get("completion")),
                    image_input="image" in modalities,
                    context_length=context if isinstance(context, int) else None,
                )
            )
        models.sort(key=lambda model: model.name.lower())
        return models

    async def _get_data(self, path: str, api_key: str | None) -> Any:
        """``data`` of a GET answer of OpenRouter.

        Raises:
            FatalError: 401/403 — the key is not accepted (or may not do it).
            RetryableError: OpenRouter is unavailable.
        """
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        try:
            response = await self._http.get(
                f"{self._base()}{path}", headers=headers, timeout=INFO_TIMEOUT
            )
        except httpx.HTTPError as error:
            raise RetryableError("OpenRouter недоступен") from error
        if response.status_code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise FatalError("OpenRouter не принял ключ: проверьте его в openrouter.ai → Keys")
        if not response.is_success:
            raise RetryableError(f"OpenRouter недоступен (HTTP {response.status_code})")
        try:
            return (response.json() or {}).get("data")
        except ValueError as error:
            raise RetryableError("OpenRouter вернул непонятный ответ") from error

    @staticmethod
    def _base() -> str:
        """Base URL without the trailing slash."""
        return settings.OPENROUTER.BASE_URL.rstrip("/")

    @staticmethod
    def _error(response: httpx.Response) -> Exception:
        """Block error for an answer of OpenRouter."""
        code = response.status_code
        try:
            message = str(response.json()["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = f"HTTP {code}"
        if code == httpx.codes.TOO_MANY_REQUESTS or code >= 500:
            return RetryableError(f"ИИ перегружен, повторим позже ({message})")
        if code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            return FatalError("OpenRouter не принял ключ: проверьте подключение «OpenRouter»")
        if code == httpx.codes.PAYMENT_REQUIRED:
            return FatalError(
                "На счёте OpenRouter закончились средства: пополните баланс (Credits)"
            )
        return FatalError(f"ИИ отклонил запрос: {message}")


def data_url(image: bytes) -> str:
    """``data:`` URL of a photo: its type by the first bytes (Telegram photos are JPEG, a picture
    sent as a file may be PNG or WebP).
    """
    if image.startswith(b"\x89PNG"):
        mime = "image/png"
    elif image[:4] == b"RIFF" and image[8:12] == b"WEBP":
        mime = "image/webp"
    else:
        mime = "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(image).decode()}"


def _number(value: Any) -> float | None:
    """A number of an answer (OpenRouter sends prices as strings), ``None`` if there is none."""
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _per_million(value: Any) -> float | None:
    """Price per token → per 1M tokens; negative (varies, e.g. ``openrouter/auto``) — ``None``."""
    price = _number(value)
    if price is None or price < 0:
        return None
    return round(price * _PER_MILLION, 6)


def _sse_chunk(line: str) -> dict[str, Any] | None:
    """Кусок потока OpenRouter: ``None`` — пропустить строку, ``{}`` — поток закончен."""
    if not line.startswith("data:"):
        return None  # ": OPENROUTER PROCESSING" и пустые строки
    data = line[5:].strip()
    if data == "[DONE]":
        return {}
    try:
        chunk = json.loads(data)
    except ValueError:
        return None
    return chunk if isinstance(chunk, dict) and chunk else None
