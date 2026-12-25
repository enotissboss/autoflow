"""HTTP of the blockchain explorers: one GET/POST with errors of blocks, and raw-amount helpers.

Keys are passed in headers or query strings and never logged: errors keep only the name of
the explorer and the status.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import httpx

from allautimize.application.blocks.base import FatalError, RetryableError

__all__ = ["ExplorerHttp", "from_raw", "from_ms", "from_seconds"]


def from_raw(raw: Any, decimals: int) -> Decimal:
    """Amount of an asset from its raw integer (sun, wei, satoshi, token units; also ``0x…``)."""
    text = str(raw or "0").strip()
    value = int(text, 16) if text.lower().startswith("0x") else int(text)
    return Decimal(value).scaleb(-decimals)


def from_ms(value: Any) -> datetime:
    """Aware time of a unix time in milliseconds."""
    return datetime.fromtimestamp(int(value) / 1000, UTC)


def from_seconds(value: Any) -> datetime:
    """Aware time of a unix time in seconds (also ``0x…``)."""
    text = str(value)
    return datetime.fromtimestamp(int(text, 16) if text.startswith("0x") else int(text), UTC)


class ExplorerHttp:
    """Requests to one explorer with the errors of blocks.

    - 429 / 5xx / network → :class:`RetryableError` (``Retry-After`` if the explorer sent it);
    - 401 / 403 → :class:`FatalError` «ключ не принят»;
    - other 4xx → :class:`FatalError`.
    """

    def __init__(self, http: httpx.AsyncClient, name: str) -> None:
        """Init.

        Args:
            http: HTTP client of the process with the timeout of the explorers.
            name: Name of the explorer for the user: «Tronscan».
        """
        self._http = http
        self.name = name

    async def get(self, url: str, **kwargs: Any) -> Any:
        """GET with JSON answer; see the class for errors."""
        return await self._send("GET", url, **kwargs)

    async def post(self, url: str, **kwargs: Any) -> Any:
        """POST with JSON answer; see the class for errors."""
        return await self._send("POST", url, **kwargs)

    async def _send(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            response = await self._http.request(method, url, **kwargs)
        except httpx.TimeoutException as error:
            raise RetryableError(f"{self.name} не ответил вовремя") from error
        except httpx.HTTPError as error:
            raise RetryableError(f"{self.name} недоступен") from error
        if response.status_code == httpx.codes.NOT_FOUND:
            return None
        self._raise_for_status(response)
        try:
            return response.json()
        except ValueError as error:
            raise RetryableError(f"{self.name} вернул неожиданный ответ") from error

    def _raise_for_status(self, response: httpx.Response) -> None:
        """Errors of blocks for a failed answer; see the class."""
        status = response.status_code
        if status == httpx.codes.TOO_MANY_REQUESTS:
            raise RetryableError(
                f"{self.name}: слишком много запросов", _retry_after(response.headers)
            )
        if status in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            raise FatalError(f"{self.name} не принял ключ API: проверьте подключение")
        if status >= 500:
            raise RetryableError(f"{self.name} недоступен (ошибка {status})")
        if not response.is_success:
            raise FatalError(f"{self.name} отклонил запрос (ошибка {status})")


def _retry_after(headers: httpx.Headers) -> float | None:
    """Seconds of ``Retry-After``, if the answer has them."""
    try:
        return float(headers.get("Retry-After", ""))
    except ValueError:
        return None
