"""Action ``http.request_each`` («HTTP-запрос по списку»): a request for every element of a list.

Instead of a loop in the graph (TZ-controls, этап 5): sanctions of every wallet in one block.
``{{ item.… }}`` and ``{{ index }}`` in the address, parameters, headers and body are the
element and its number. An element whose request failed does not stop the others: it is in
``results`` with its error, the block goes on through «Есть ошибки» (or stops the run, by the
setting).
"""

import asyncio
from time import monotonic
from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    Port,
    RetryableError,
    RetryPolicy,
    choice_field,
)
from allautimize.application.blocks.credential_kinds import API_KEY_CREDENTIAL
from allautimize.application.blocks.http.request import ERROR_PORT, HttpRequest, HttpRequestSettings
from allautimize.application.blocks.values import ListValue, list_template_field, render_item_value
from allautimize.application.models.app.graph import DEFAULT_PORT

__all__ = ["HttpRequestEach", "HttpRequestEachSettings", "HttpRequestEachOutput", "MAX_EACH"]

#: int: Most elements of one block: a request each, at the limits of the automation.
MAX_EACH = 200
#: int: Longest text of one answer in the output, characters (200 answers fit a step).
MAX_ITEM_TEXT = 5000
#: float: Time of the block; the elements left after it are «не успели» (RUN_TIMEOUT is 900).
BUDGET = 540.0
#: frozenset[str]: Settings with ``{{ item.… }}`` of the element.
ITEM_FIELDS = frozenset({"url", "params", "headers", "fields", "body"})
_ON_ERROR = {
    "port": "Остальные — дальше, выход «Есть ошибки»",
    "fail": "Остановить запуск с ошибкой",
}
_IDEMPOTENT = frozenset({"GET", "PUT", "DELETE"})


class HttpRequestEachSettings(HttpRequestSettings):
    """Settings of ``http.request_each``: those of «HTTP-запрос» and the list."""

    items: ListValue = list_template_field(
        "Список",
        examples=["{{ n2.rows }}"],
        description="Запрос на каждый элемент: {{ item.поле }} — элемент, {{ index }} — номер",
    )
    on_error: str = choice_field("Если запрос элемента не удался", _ON_ERROR, "port")
    pause_ms: int = Field(
        default=200, ge=0, le=10_000, title="Пауза между запросами, мс", description="Лимиты API"
    )


class HttpItemResult(BlockOutput):
    """Answer for one element."""

    index: int = Field(title="Номер элемента (с 1)")
    # Any: the element of the list as it came, for the next blocks ({{ item.address }}).
    item: Any = Field(default=None, title="Элемент")
    ok: bool = Field(title="Успешно (код 2xx)")
    status: int = Field(default=0, title="Код ответа (0 — нет ответа)")
    # Any: what the service returned for the element.
    body: Any = Field(default=None, title="Ответ (JSON)")
    text: str = Field(default="", title="Ответ текстом")
    error: str = Field(default="", title="Ошибка")


class HttpRequestEachOutput(BlockOutput):
    """Output of ``http.request_each``."""

    results: list[HttpItemResult] = Field(
        title="Ответы по элементам", description="{{ nX.results.0.body.… }}"
    )
    ok_count: int = Field(title="Успешных")
    failed_count: int = Field(title="С ошибкой")
    total: int = Field(title="Элементов")


class HttpRequestEach(Block[HttpRequestEachSettings, HttpRequestEachOutput]):
    """Sends a request for every element of a list and gives the answers as a list."""

    type: ClassVar[str] = "http.request_each"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "params",
            "headers",
            "response",
            "on_error",
            "timeout",
            "pause_ms",
        }
    )
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "HTTP-запрос по списку"
    description: ClassVar[str] = (
        "Запрос к API на каждый элемент списка (до 200): проверить каждый кошелёк, каждую "
        "строку. Ответы — списком."
    )
    credential_type: ClassVar[str | None] = API_KEY_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(DEFAULT_PORT, "Все успешно"),
        Port(ERROR_PORT, "Есть ошибки"),
    )
    timeout: ClassVar[float] = 600.0
    # A repeat of the block would send the requests of the elements done again.
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=1)
    item_template_fields: ClassVar[frozenset[str]] = ITEM_FIELDS
    Settings = HttpRequestEachSettings
    Output = HttpRequestEachOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"results[].index", "results[].ok", "results[].status"}
    )

    def __init__(self) -> None:
        """Init: one element is sent by «HTTP-запрос» itself."""
        self._single = HttpRequest()

    async def run(
        self, settings: HttpRequestEachSettings, ctx: ExecutionContext
    ) -> BlockResult[HttpRequestEachOutput]:
        """Send the requests one by one.

        Raises:
            FatalError: The list is too long; with «Остановить запуск» — the first failed
                element (the text names it).
        """
        if len(settings.items) > MAX_EACH:
            raise FatalError(f"Слишком длинный список: {len(settings.items)} > {MAX_EACH}")
        started = monotonic()
        results: list[HttpItemResult] = []
        for index, item in enumerate(settings.items, start=1):
            if monotonic() - started > BUDGET:
                result = HttpItemResult(
                    index=index, item=item, ok=False, error="Не успели: вышло время блока"
                )
            else:
                if index > 1 and settings.pause_ms:
                    await asyncio.sleep(settings.pause_ms / 1000)
                result = await self._one(settings, item, index, ctx)
            if not result.ok and settings.on_error == "fail":
                raise FatalError(f"Элемент {index}: {result.error}")
            results.append(result)
        ok_count = sum(1 for r in results if r.ok)
        output = HttpRequestEachOutput(
            results=results,
            ok_count=ok_count,
            failed_count=len(results) - ok_count,
            total=len(results),
        )
        return BlockResult(output, DEFAULT_PORT if ok_count == len(results) else ERROR_PORT)

    async def _one(
        self, settings: HttpRequestEachSettings, item: Any, index: int, ctx: ExecutionContext
    ) -> HttpItemResult:
        """The request of one element; one repeat after 429/5xx or no answer."""
        try:
            one = self._settings_of(settings, item, index)
        except FatalError as error:
            return HttpItemResult(index=index, item=item, ok=False, error=error.message)
        for attempt in (1, 2):
            try:
                reply = (await self._single.run(one, ctx)).output
            except RetryableError as error:
                if attempt == 1:
                    await asyncio.sleep(min(error.retry_after or 2.0, 10.0))
                    continue
                return HttpItemResult(index=index, item=item, ok=False, error=error.message)
            except FatalError as error:
                return HttpItemResult(index=index, item=item, ok=False, error=error.message)
            busy = reply.status == 429 or reply.status >= 500
            if attempt == 1 and busy and one.method in _IDEMPOTENT:
                retry = reply.headers.get("retry-after", "")
                await asyncio.sleep(min(float(retry) if retry.isdigit() else 2.0, 10.0))
                continue
            detail = reply.text.strip()[:300]
            return HttpItemResult(
                index=index,
                item=item,
                ok=reply.ok,
                status=reply.status,
                body=reply.body,
                text=reply.text[:MAX_ITEM_TEXT],
                error="" if reply.ok else f"Сервис ответил {reply.status}: {detail}".rstrip(": "),
            )
        raise AssertionError("unreachable")  # pragma: no cover

    def _settings_of(
        self, settings: HttpRequestEachSettings, item: Any, index: int
    ) -> HttpRequestSettings:
        """Settings of «HTTP-запрос» for one element; a service error comes back as an answer.

        Raises:
            FatalError: The element has no field of a template, or the address is wrong.
        """
        data = {"item": item, "index": index}
        raw = settings.model_dump(exclude={"items", "pause_ms", "on_error"})
        for name in ITEM_FIELDS:
            raw[name] = render_item_value(raw[name], data)
        raw["on_error"] = "port"
        return self._single.parse_settings(raw)
