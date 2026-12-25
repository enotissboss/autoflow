"""Action ``http.request`` («HTTP-запрос»): a request to any API, optionally with an API key.

The request goes through :meth:`ExecutionContext.http`: public addresses only, the limits of
the automation. The key of an ``api_key`` credential goes only to its allowed domain.
"""

import base64
import json
from typing import Any, ClassVar
from urllib.parse import urlencode
from uuid import UUID

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    HttpReply,
    Port,
    RetryableError,
    choice_field,
    optional_credential_field,
    template_field,
)
from allautimize.application.blocks.credential_kinds import API_KEY_CREDENTIAL
from allautimize.application.models.app.graph import DEFAULT_PORT

__all__ = [
    "HttpRequest",
    "HttpRequestSettings",
    "HttpRequestOutput",
    "KeyValue",
    "ERROR_PORT",
    "apply_key",
    "reply_body",
]

#: str: Port of an answer 4xx/5xx when «Ошибка сервиса» is «Идти по выходу».
ERROR_PORT = "error"
#: int: Longest text of the answer in the output, characters.
MAX_TEXT = 100_000

_METHODS = {m: m for m in ("GET", "POST", "PUT", "PATCH", "DELETE")}
_BODIES = {
    "none": "Нет",
    "json_fields": "JSON из полей",
    "json": "JSON (текстом)",
    "form": "Форма (x-www-form-urlencoded)",
    "text": "Текст",
}
_RESPONSES = {"json": "JSON", "text": "Текст"}
_ON_ERROR = {"fail": "Остановить запуск с ошибкой", "port": "Идти по выходу «Ошибка»"}
#: frozenset[str]: Methods repeated after 429/5xx: a repeat changes nothing twice.
_IDEMPOTENT = frozenset({"GET", "PUT", "DELETE"})


class KeyValue(BlockSettings):
    """A pair «имя — значение» (parameter, header, field)."""

    name: str = Field(title="Имя", min_length=1, max_length=200)
    # Any: a whole template {{ n1.price }} keeps its type (a number stays a number in JSON);
    # in the form the field is a text field.
    value: Any = Field(
        default="", title="Значение", json_schema_extra={"x-template": True, "type": "string"}
    )

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return value.strip()


class HttpRequestSettings(BlockSettings):
    """Settings of ``http.request``."""

    method: str = choice_field("Метод", _METHODS, "GET")
    url: str = template_field(
        "Адрес", min_length=1, max_length=2000, examples=["https://api.example.com/orders"]
    )
    credential_id: UUID | None = optional_credential_field(
        "API-ключ (необязательно)", API_KEY_CREDENTIAL
    )
    params: list[KeyValue] = Field(default_factory=list, max_length=30, title="Параметры адреса")
    headers: list[KeyValue] = Field(
        default_factory=list,
        max_length=30,
        title="Заголовки",
        description="Секреты сюда не пишите: для них есть подключение «API-ключ»",
    )
    body_type: str = choice_field("Тело запроса", _BODIES, "none")
    fields: list[KeyValue] = Field(
        default_factory=list,
        max_length=50,
        title="Поля тела",
        description="Для «JSON из полей» и «Форма»: данные из прошлых блоков сохраняют свой тип",
    )
    body: str = template_field(
        "Тело (текстом)",
        default="",
        max_length=100_000,
        description="Для «JSON (текстом)» и «Текст»",
    )
    response: str = choice_field("Ответ", _RESPONSES, "json")
    on_error: str = choice_field("Если сервис ответил ошибкой", _ON_ERROR, "fail")
    timeout: int = Field(default=15, ge=1, le=30, title="Ждать ответ, секунд")

    @field_validator("method")
    @classmethod
    def _method(cls, value: str) -> str:
        value = value.upper()
        if value not in _METHODS:
            raise ValueError("Выберите метод из списка")
        return value

    @field_validator("url")
    @classmethod
    def _url(cls, value: str) -> str:
        value = value.strip()
        if "{{" not in value and not value.startswith(("http://", "https://")):
            raise ValueError("Адрес начинается с http:// или https://")
        return value


class HttpRequestOutput(BlockOutput):
    """Output of ``http.request``."""

    status: int = Field(title="Код ответа")
    ok: bool = Field(title="Успешно (код 2xx)")
    # Any: what the service returned — its fields are reached as {{ n3.body.order.id }}.
    body: Any = Field(default=None, title="Ответ (JSON)")
    text: str = Field(default="", title="Ответ текстом")
    headers: dict[str, str] = Field(default_factory=dict, title="Заголовки ответа")


def _text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list, bool)):
        return json.dumps(value, ensure_ascii=False)
    return str(value)


def apply_key(data: dict[str, Any], headers: dict[str, str], params: list[tuple[str, str]]) -> str:
    """Put the secret of an ``api_key`` credential where it goes.

    Returns:
        The domain the secret may go to.
    """
    secret = str(data["secret"])
    auth, name = data.get("auth", "bearer"), str(data.get("name") or "")
    if auth == "bearer":
        headers["Authorization"] = f"Bearer {secret}"
    elif auth == "header":
        headers[name or "X-API-Key"] = secret
    elif auth == "query":
        params.append((name or "api_key", secret))
    else:
        pair = f"{data.get('username', '')}:{secret}".encode()
        headers["Authorization"] = f"Basic {base64.b64encode(pair).decode()}"
    return str(data["allowed_domain"])


def reply_body(reply: HttpReply) -> Any:
    """JSON of an answer, or ``None`` if it is not JSON."""
    try:
        return reply.json()
    except ValueError:
        return None


class HttpRequest(Block[HttpRequestSettings, HttpRequestOutput]):
    """Sends a request to any API and gives its answer to the next blocks."""

    type: ClassVar[str] = "http.request"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "params",
            "headers",
            "response",
            "on_error",
            "timeout",
        }
    )
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "HTTP-запрос"
    description: ClassVar[str] = (
        "Запрос к любому сервису с API: получить или отправить данные. Ответ доступен "
        "следующим блокам."
    )
    credential_type: ClassVar[str | None] = API_KEY_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (Port(DEFAULT_PORT, "Успех"), Port(ERROR_PORT, "Ошибка"))
    timeout: ClassVar[float] = 45.0
    Settings = HttpRequestSettings
    Output = HttpRequestOutput

    async def run(
        self, settings: HttpRequestSettings, ctx: ExecutionContext
    ) -> BlockResult[HttpRequestOutput]:
        """Send the request.

        Raises:
            FatalError: Address not allowed, body is not JSON, the service rejected it.
            RetryableError: No answer, 429/5xx of a repeatable method.
        """
        headers = {h.name: _text(h.value) for h in settings.headers if h.name}
        params = [(p.name, _text(p.value)) for p in settings.params if p.name]
        allowed: str | None = None
        if settings.credential_id is not None:
            data = await ctx.credential(settings.credential_id, API_KEY_CREDENTIAL)
            allowed = apply_key(data, headers, params)
        content = self._body(settings, headers)
        http = await ctx.http()
        reply = await http.request(
            settings.method,
            str(settings.url).strip(),
            params=params,
            headers=headers,
            content=content,
            timeout=float(settings.timeout),
            allowed_host=allowed,
        )
        ok = 200 <= reply.status < 300
        body = reply_body(reply) if settings.response == "json" else None
        output = HttpRequestOutput(
            status=reply.status,
            ok=ok,
            body=body,
            text=reply.text[:MAX_TEXT],
            headers=reply.headers,
        )
        if ok:
            return BlockResult(output)
        if settings.on_error == "port":
            return BlockResult(output, ERROR_PORT)
        detail = reply.text.strip()[:300]
        message = f"Сервис ответил {reply.status}" + (f": {detail}" if detail else "")
        if (reply.status == 429 or reply.status >= 500) and settings.method in _IDEMPOTENT:
            retry = reply.headers.get("retry-after", "")
            raise RetryableError(message, float(retry) if retry.isdigit() else None)
        raise FatalError(message)

    @staticmethod
    def _body(settings: HttpRequestSettings, headers: dict[str, str]) -> bytes | None:
        """Bytes of the body and its Content-Type.

        Raises:
            FatalError: «JSON (текстом)» is not JSON after the data were put in.
        """
        kind = settings.body_type
        lower = {k.lower() for k in headers}

        def typed(content_type: str) -> None:
            if "content-type" not in lower:
                headers["Content-Type"] = content_type

        if kind == "json_fields":
            typed("application/json")
            return json.dumps(
                {f.name: f.value for f in settings.fields}, ensure_ascii=False
            ).encode()
        if kind == "form":
            typed("application/x-www-form-urlencoded")
            return urlencode([(f.name, _text(f.value)) for f in settings.fields]).encode()
        if kind == "json":
            try:
                json.loads(settings.body or "null")
            except ValueError as error:
                raise FatalError(
                    "Тело — не JSON после подстановки данных. Данные с кавычками вставляйте "
                    "через «JSON из полей»"
                ) from error
            typed("application/json")
            return settings.body.encode()
        if kind == "text":
            typed("text/plain; charset=utf-8")
            return settings.body.encode()
        return None
