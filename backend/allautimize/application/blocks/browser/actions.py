"""Action ``browser.actions`` («Действия на сайте»): open a site, press, type, wait, screenshot.

The user writes what is seen on the screen («Войти», «Email»), not CSS selectors. The steps
run in a clean browser of the ``browser`` process (:meth:`ExecutionContext.browser`); a failed
step goes to the «Ошибка» output with its number, the reason and a screenshot of that moment.
Screenshots live only while the run goes on (``shot:…`` references, see
``repositories/redis/screenshots.py``).
"""

import copy
from typing import Any, ClassVar

from pydantic import Field, field_validator, model_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    Port,
    choice_field,
)
from allautimize.application.blocks.templates import has_template
from allautimize.application.models.app.browser import (
    MAX_SHOTS,
    MAX_STEPS,
    MAX_WAIT_TOTAL,
    BrowserStep,
    StepKind,
)
from allautimize.application.models.app.graph import DEFAULT_PORT
from allautimize.core.settings import settings as app_settings

__all__ = ["BrowserActions", "BrowserActionsSettings", "BrowserActionsOutput", "StepSettings"]

#: str: Port of a failed step when «Если шаг не удался» is «Идти по выходу».
ERROR_PORT = "error"
#: str: What the history shows instead of a hidden typed value.
HIDDEN = "•••"

_KINDS = {
    StepKind.OPEN.value: "Перейти на страницу",
    StepKind.CLICK.value: "Нажать по надписи",
    StepKind.TYPE.value: "Вписать текст",
    StepKind.WAIT.value: "Ждать",
    StepKind.SCREENSHOT.value: "Скриншот",
}
_ON_ERROR = {"port": "Идти по выходу «Ошибка»", "fail": "Остановить запуск с ошибкой"}


def _only(kind: StepKind, template: bool = False) -> dict[str, Any]:
    """Form extras of a field shown only for one kind of step."""
    extra: dict[str, Any] = {"x-show-if": {"kind": kind.value}}
    if template:
        extra["x-template"] = True
    return extra


class StepSettings(BlockSettings):
    """One step; only the fields of its kind are shown and used."""

    kind: str = choice_field("Действие", _KINDS, StepKind.OPEN.value)
    url: str = Field(
        default="",
        max_length=2000,
        title="Адрес",
        examples=["https://example.com/login"],
        json_schema_extra=_only(StepKind.OPEN, template=True),
    )
    text: str = Field(
        default="",
        max_length=300,
        title="Надпись",
        description="Как на экране: «Войти», «Отправить заявку»",
        json_schema_extra=_only(StepKind.CLICK, template=True),
    )
    exact: bool = Field(
        default=False,
        title="Точно как написано",
        description="Выключено — надпись может быть частью текста, регистр не важен",
        json_schema_extra=_only(StepKind.CLICK),
    )
    nth: int = Field(
        default=1,
        ge=1,
        le=50,
        title="Какую по счёту, если их несколько",
        json_schema_extra=_only(StepKind.CLICK),
    )
    field: str = Field(
        default="",
        max_length=300,
        title="Поле: подпись или подсказка в нём",
        description="Пусто — поле, где сейчас курсор (сначала нажмите по полю)",
        json_schema_extra=_only(StepKind.TYPE, template=True),
    )
    value: str = Field(
        default="",
        max_length=5000,
        title="Текст",
        description="Пароли здесь хранятся в схеме открыто: включите «Скрыть значение в истории»",
        json_schema_extra=_only(StepKind.TYPE, template=True),
    )
    clear: bool = Field(default=True, title="Очистить поле", json_schema_extra=_only(StepKind.TYPE))
    enter: bool = Field(
        default=False, title="Нажать Enter после", json_schema_extra=_only(StepKind.TYPE)
    )
    hide: bool = Field(
        default=False,
        title="Скрыть значение в истории",
        json_schema_extra=_only(StepKind.TYPE),
    )
    seconds: int = Field(
        default=3,
        ge=1,
        le=MAX_WAIT_TOTAL,
        title="Секунд",
        json_schema_extra=_only(StepKind.WAIT),
    )
    full_page: bool = Field(
        default=False,
        title="Вся страница целиком",
        description="Выключено — только видимая часть",
        json_schema_extra=_only(StepKind.SCREENSHOT),
    )

    @field_validator("kind")
    @classmethod
    def _kind(cls, value: str) -> str:
        if value not in _KINDS:
            raise ValueError("Выберите действие из списка")
        return value


class BrowserActionsSettings(BlockSettings):
    """Settings of ``browser.actions``."""

    steps: list[StepSettings] = Field(
        min_length=1,
        max_length=MAX_STEPS,
        title="Шаги",
        description=(
            "По порядку, первый — «Перейти на страницу». Тестовый запуск тоже нажимает "
            "и отправляет формы по-настоящему"
        ),
        default_factory=lambda: [StepSettings()],
    )
    error_screenshot: bool = Field(
        default=True,
        title="Скриншот при ошибке",
        description="Снимок страницы в момент, когда шаг не удался",
    )
    on_error: str = choice_field("Если шаг не удался", _ON_ERROR, "port")

    @model_validator(mode="after")
    def _steps(self) -> "BrowserActionsSettings":
        if self.steps[0].kind != StepKind.OPEN.value:
            raise ValueError("Первый шаг — «Перейти на страницу»")
        for number, step in enumerate(self.steps, start=1):
            _check_step(number, step)
        waited = sum(s.seconds for s in self.steps if s.kind == StepKind.WAIT.value)
        if waited > MAX_WAIT_TOTAL:
            raise ValueError(f"Все шаги «Ждать» вместе — не больше {MAX_WAIT_TOTAL} с")
        shots = sum(1 for s in self.steps if s.kind == StepKind.SCREENSHOT.value)
        if shots > MAX_SHOTS:
            raise ValueError(f"Шагов «Скриншот» — не больше {MAX_SHOTS}")
        return self


def _check_step(number: int, step: StepSettings) -> None:
    """Required field of the kind of a step.

    Raises:
        ValueError: The field is empty or wrong.
    """
    if step.kind == StepKind.OPEN.value:
        url = step.url.strip()
        if not url:
            raise ValueError(f"Шаг {number}: укажите адрес")
        # Только настоящий шаблон откладывает проверку до запуска (там адрес уже подставлен).
        # Голое «{{» — не шаблон: иначе «file:///…{{» открыл бы файлы контейнера browser.
        if not has_template(url) and not url.startswith(("http://", "https://")):
            raise ValueError(f"Шаг {number}: адрес начинается с http:// или https://")
    elif step.kind == StepKind.CLICK.value and not step.text.strip():
        raise ValueError(f"Шаг {number}: укажите надпись, по которой нажать")


class BrowserActionsOutput(BlockOutput):
    """Output of ``browser.actions``."""

    ok: bool = Field(title="Все шаги прошли")
    failed_step: int = Field(default=0, title="Номер шага с ошибкой (0 — без ошибок)")
    error: str = Field(default="", title="Причина ошибки")
    url: str = Field(default="", title="Адрес страницы в конце")
    title: str = Field(default="", title="Заголовок страницы")
    text: str = Field(default="", title="Текст страницы")
    screenshot: str = Field(default="", title="Скриншот (последний)")
    screenshots: list[str] = Field(default_factory=list, title="Все скриншоты по порядку")
    error_screenshot: str = Field(default="", title="Скриншот ошибки")


class BrowserActions(Block[BrowserActionsSettings, BrowserActionsOutput]):
    """Opens a site in a clean browser and does the steps: press, type, wait, screenshot."""

    type: ClassVar[str] = "browser.actions"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"error_screenshot", "on_error"})
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Действия на сайте"
    description: ClassVar[str] = (
        "Открывает сайт и по шагам нажимает по надписям, вписывает текст, ждёт и делает "
        "скриншоты. Текст страницы и снимки — следующим блокам; снимки удаляются после запуска."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port(DEFAULT_PORT, "Успех"), Port(ERROR_PORT, "Ошибка"))
    # The browser has its own limit (BROWSER__RUN_TIMEOUT); here — the queue and the answer too.
    timeout: ClassVar[float] = float(app_settings.BROWSER.RUN_TIMEOUT + 20)
    Settings = BrowserActionsSettings
    Output = BrowserActionsOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"error"})

    def history_input(self, settings: dict[str, Any]) -> dict[str, Any]:
        """Typed values of the steps with «Скрыть значение в истории» are hidden."""
        steps = settings.get("steps")
        if not isinstance(steps, list) or not any(
            isinstance(s, dict) and s.get("hide") for s in steps
        ):
            return settings
        shown = copy.deepcopy(settings)
        for step in shown["steps"]:
            if isinstance(step, dict) and step.get("hide") and step.get("value"):
                step["value"] = HIDDEN
        return shown

    async def run(
        self, settings: BrowserActionsSettings, ctx: ExecutionContext
    ) -> BlockResult[BrowserActionsOutput]:
        """Run the steps in the browser.

        Raises:
            FatalError: A step failed and «Если шаг не удался» is «Остановить запуск».
            RetryableError: The browser is unavailable.
        """
        browser = await ctx.browser()
        outcome = await browser.run(
            [_step(step) for step in settings.steps], settings.error_screenshot
        )
        output = BrowserActionsOutput(
            ok=outcome.ok,
            failed_step=outcome.failed_step,
            error=outcome.error,
            url=outcome.url,
            title=outcome.title,
            text=outcome.text,
            screenshot=outcome.screenshots[-1] if outcome.screenshots else "",
            screenshots=outcome.screenshots,
            error_screenshot=outcome.error_screenshot,
        )
        if outcome.ok:
            return BlockResult(output)
        if settings.on_error == "port":
            return BlockResult(output, ERROR_PORT)
        raise FatalError(outcome.error or f"Шаг {outcome.failed_step} не удался")


def _step(step: StepSettings) -> BrowserStep:
    """Step for the browser: only the fields of its kind."""
    return BrowserStep(
        kind=StepKind(step.kind),
        url=step.url.strip(),
        text=step.text.strip(),
        exact=step.exact,
        nth=step.nth,
        field=step.field.strip(),
        value=step.value,
        clear=step.clear,
        enter=step.enter,
        seconds=step.seconds if step.kind == StepKind.WAIT.value else 0,
        full_page=step.full_page,
    )
