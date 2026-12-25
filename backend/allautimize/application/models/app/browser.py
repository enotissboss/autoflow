"""Steps of «Действия на сайте» and the result of a scenario, as the block and the browser
see them."""

import re
from enum import StrEnum

from pydantic import Field

from allautimize.core.models.base import BaseModel

__all__ = [
    "StepKind",
    "BrowserStep",
    "BrowserOutcome",
    "SHOT_PREFIX",
    "MAX_STEPS",
    "MAX_WAIT_TOTAL",
    "MAX_SHOTS",
    "MAX_TEXT",
    "is_screenshot",
]

#: str: Start of a reference to a screenshot of a run: ``shot:<execution_id>:<n>``.
SHOT_PREFIX = "shot:"
#: re.Pattern: A template of a screenshot of «Действия на сайте»: ``{{ n2.screenshot }}``,
#: ``{{ n2.error_screenshot }}``, ``{{ n2.screenshots.0 }}``.
_SHOT_TEMPLATE = re.compile(
    r"^\{\{\s*[^.{}\s]+\.(error_screenshot|screenshot|screenshots\.\d+)\s*\}\}$"
)
#: int: Steps in one block.
MAX_STEPS = 30
#: int: All «Ждать» steps of one block together, seconds.
MAX_WAIT_TOTAL = 300
#: int: «Скриншот» steps in one block.
MAX_SHOTS = 3
#: int: Visible text of the page in the output, characters.
MAX_TEXT = 20_000


class StepKind(StrEnum):
    """Kind of a step."""

    #: Open an address in the same tab.
    OPEN = "open"
    #: Press a visible element with a caption.
    CLICK = "click"
    #: Type a text into a field.
    TYPE = "type"
    #: A pause.
    WAIT = "wait"
    #: A screenshot of the page.
    SCREENSHOT = "screenshot"


class BrowserStep(BaseModel):
    """One step with the templates already put in. Only the fields of its kind matter."""

    kind: StepKind
    #: str: «Перейти на страницу».
    url: str = ""
    #: str: «Нажать по надписи»: the caption.
    text: str = ""
    #: bool: The caption is the whole text of the element, not a part of it.
    exact: bool = False
    #: int: Which of the elements with the caption, from the top (1 — the first).
    nth: int = Field(default=1, ge=1)
    #: str: «Вписать текст»: label or placeholder of the field; empty — the focused one.
    field: str = ""
    #: str: «Вписать текст»: what to type.
    value: str = ""
    #: bool: Clear the field first.
    clear: bool = True
    #: bool: Press Enter after typing.
    enter: bool = False
    #: int: «Ждать»: seconds.
    seconds: int = Field(default=0, ge=0)
    #: bool: «Скриншот»: the whole page, not only the visible part.
    full_page: bool = False


class BrowserOutcome(BaseModel):
    """Result of a scenario for the block; screenshots are references ``shot:…`` of the run."""

    ok: bool
    #: int: Number of the failed step from 1; 0 — no error.
    failed_step: int = 0
    error: str = ""
    url: str = ""
    title: str = ""
    text: str = ""
    screenshots: list[str] = Field(default_factory=list)
    error_screenshot: str = ""


def is_screenshot(value: str) -> bool:
    """A reference ``shot:…`` or a template of a screenshot, not a ``file_id`` of a bot."""
    value = value.strip()
    return value.startswith(SHOT_PREFIX) or _SHOT_TEMPLATE.match(value) is not None
