"""Messages between the executor and the ``browser`` process: a scenario and its result."""

from uuid import UUID

from pydantic import Field

from allautimize.application.models.app.browser import BrowserStep
from allautimize.core.models.base import BaseModel

__all__ = ["BrowserTask", "BrowserReply"]


class BrowserTask(BaseModel):
    """A scenario of «Действия на сайте» to run in a clean browser.

    Attributes:
        execution_id: Run of the block (for the logs).
        node_id: Node of the block (for the logs).
        steps: Steps with the templates put in.
        error_screenshot: Take a screenshot when a step fails.
    """

    execution_id: UUID
    node_id: str
    steps: list[BrowserStep]
    error_screenshot: bool = True


class BrowserReply(BaseModel):
    """Result of a scenario: what the page showed and the screenshots.

    Attributes:
        ok: All steps passed.
        failed_step: Number of the failed step from 1; 0 — no error.
        error: Reason for the user.
        url: Address after the last step.
        title: Title of the page.
        text: Visible text of the page.
        screenshots: Screenshots of the «Скриншот» steps in order, JPEG in base64.
        error_screenshot: Screenshot at the moment of the error, JPEG in base64; empty — none.
        crashed: Chromium itself failed, not a step: the executor tries the block again.
    """

    ok: bool
    failed_step: int = 0
    error: str = ""
    url: str = ""
    title: str = ""
    text: str = ""
    screenshots: list[str] = Field(default_factory=list)
    error_screenshot: str = ""
    crashed: bool = False
