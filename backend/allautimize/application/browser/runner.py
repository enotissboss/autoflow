"""Steps of «Действия на сайте» on a page of Playwright.

An element is found by what the user sees: a caption («Войти») — buttons and links first, then
any visible text; a field — by its label, then by the placeholder. A step that cannot be done
stops the scenario: its number, the reason and (optionally) a screenshot of the page go back.
"""

import asyncio
import base64
from typing import Any
from urllib.parse import urlsplit

from playwright.async_api import BrowserContext, Error, Locator, Page
from playwright.async_api import TimeoutError as PlaywrightTimeout

from allautimize.application.browser.pool import BrowserPool
from allautimize.application.browser.proxy import BLOCKED, DENIED_HEADER, EgressProxy
from allautimize.application.models.app.browser import MAX_TEXT, BrowserStep, StepKind
from allautimize.application.models.messages.browser import BrowserReply, BrowserTask
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = ["ScenarioRunner"]

logger = get_logger(__name__)

#: int: Highest screenshot of «вся страница», px: the limit of Telegram for a photo.
MAX_SHOT_HEIGHT = 8000
#: int: Biggest screenshot, bytes.
MAX_SHOT_SIZE = 5 * 1024 * 1024
#: int: JPEG quality of screenshots.
SHOT_QUALITY = 70
#: float: How often a step looks for its element while waiting, seconds.
_POLL = 0.25
#: float: Pause after a click: a new tab or a navigation has time to start, seconds.
_AFTER_CLICK = 0.5
#: frozenset[str]: Schemes a step may open: only these go through the checking proxy.
_WEB_SCHEMES = frozenset({"http", "https"})
_SCHEME_ERROR = "адрес должен начинаться с http:// или https://"


class _StepFailed(Exception):
    """A step cannot be done; the text is for the user (without the step number)."""


class ScenarioRunner:
    """Runs scenarios in clean contexts of :class:`BrowserPool`."""

    def __init__(self, pool: BrowserPool, proxy: EgressProxy) -> None:
        """Init.

        Args:
            pool: Chromium of the process.
            proxy: Checking proxy: why an address was refused.
        """
        self._pool = pool
        self._proxy = proxy

    async def run(self, task: BrowserTask) -> BrowserReply:
        """Run the steps of a scenario; a failed step is in the reply, not an exception.

        Raises:
            playwright.async_api.Error: Chromium itself failed (not a step).
        """
        context = await self._pool.context()
        try:
            return await _Scenario(context, self._proxy, task).run()
        finally:
            await context.close()


class _Scenario:
    """One scenario: its tabs and screenshots."""

    def __init__(self, context: BrowserContext, proxy: EgressProxy, task: BrowserTask) -> None:
        self._context = context
        self._proxy = proxy
        self._task = task
        self._pages: list[Page] = []
        self._page: Page | None = None
        self._shots: list[str] = []
        self._log = {"execution_id": str(task.execution_id), "node_id": task.node_id}
        context.on("page", self._new_page)
        context.set_default_timeout(settings.BROWSER.STEP_TIMEOUT * 1000)
        context.set_default_navigation_timeout(settings.BROWSER.PAGE_TIMEOUT * 1000)

    def _new_page(self, page: Page) -> None:
        """A tab of the scenario: dialogs are closed at once."""
        self._pages.append(page)
        page.on("dialog", lambda dialog: asyncio.ensure_future(dialog.dismiss()))

    async def run(self) -> BrowserReply:
        self._page = await self._context.new_page()
        failed, error = 0, ""
        limit = settings.BROWSER.RUN_TIMEOUT
        number = 0
        try:
            async with asyncio.timeout(limit):
                for number, step in enumerate(self._task.steps, start=1):
                    await self._step(step)
        except _StepFailed as failure:
            failed, error = number, f"Шаг {number}: {failure}"
        except TimeoutError:
            failed, error = number, f"Шаг {number}: сценарий не уложился в {limit} с"
        error_shot = ""
        if failed and self._task.error_screenshot:
            error_shot = await self._error_shot()
        if failed:
            logger.info(
                "Browser scenario failed.",
                extra={"context": {**self._log, "step": failed, "kind": self._kind(failed)}},
            )
        return BrowserReply(
            ok=not failed,
            failed_step=failed,
            error=error,
            url=self.page.url,
            title=await _safe_title(self.page),
            text=await _safe_text(self.page),
            screenshots=self._shots,
            error_screenshot=error_shot,
        )

    @property
    def page(self) -> Page:
        """The current tab."""
        assert self._page is not None
        return self._page

    def _kind(self, number: int) -> str:
        return str(self._task.steps[number - 1].kind) if number else ""

    async def _step(self, step: BrowserStep) -> None:
        """Do one step.

        Raises:
            _StepFailed: The step cannot be done.
        """
        if step.kind == StepKind.OPEN:
            await self._open(step.url)
        elif step.kind == StepKind.CLICK:
            await self._click(step)
        elif step.kind == StepKind.TYPE:
            await self._type(step)
        elif step.kind == StepKind.WAIT:
            await asyncio.sleep(step.seconds)
        else:
            self._shots.append(await self._screenshot(step.full_page))

    async def _open(self, url: str) -> None:
        """Open an address in the current tab and wait until its document is loaded.

        Only ``http``/``https``: ``file:``, ``chrome:``, ``data:``… do not go through the checking
        proxy, so a scenario must never reach them (the block checks it too).
        """
        parts = urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme.lower() not in _WEB_SCHEMES:
            raise _StepFailed(_SCHEME_ERROR)
        try:
            response = await self.page.goto(url, wait_until="domcontentloaded")
        except PlaywrightTimeout as error:
            limit = settings.BROWSER.PAGE_TIMEOUT
            raise _StepFailed(f"страница {host} не открылась за {limit} с") from error
        except Error as error:
            reason = self._proxy.denial(host)
            if reason:
                raise _StepFailed(reason) from error
            raise _StepFailed(f"сайт {host} не открылся ({_short(error)})") from error
        if response is not None and response.headers.get(DENIED_HEADER.lower()) == "denied":
            raise _StepFailed(self._proxy.denial(host) or BLOCKED)
        # The page itself must not end up outside the web (204 keeps «about:blank» — that is fine).
        landed = self.page.url
        if landed != "about:blank" and urlsplit(landed).scheme.lower() not in _WEB_SCHEMES:
            raise _StepFailed(_SCHEME_ERROR)

    async def _click(self, step: BrowserStep) -> None:
        """Press the visible element with the caption."""
        page = self.page
        candidates = [
            page.get_by_role("button", name=step.text, exact=step.exact),
            page.get_by_role("link", name=step.text, exact=step.exact),
            page.get_by_text(step.text, exact=step.exact),
        ]
        target = await _find(candidates, step.nth, f"на странице нет надписи «{step.text}»")
        before = len(self._pages)
        try:
            await target.click()
        except PlaywrightTimeout as error:
            raise _StepFailed(f"не получилось нажать «{step.text}»: элемент закрыт") from error
        except Error as error:
            raise _StepFailed(f"не получилось нажать «{step.text}» ({_short(error)})") from error
        await asyncio.sleep(_AFTER_CLICK)
        if len(self._pages) > before:  # the click opened a new tab: the next steps go there
            self._page = self._pages[-1]
        try:
            await self.page.wait_for_load_state("domcontentloaded")
        except Error:
            pass  # a slow page: the next step waits for its element itself

    async def _type(self, step: BrowserStep) -> None:
        """Type the text into the field like a keyboard."""
        page = self.page
        if step.field:
            target = await _find(
                [page.get_by_label(step.field), page.get_by_placeholder(step.field)],
                1,
                f"на странице нет поля «{step.field}»",
            )
        else:
            target = page.locator(":focus")
            if await target.count() == 0:
                raise _StepFailed("курсор не стоит ни в одном поле: сначала нажмите по полю")
        try:
            if step.clear:
                await target.fill("")
            await target.press_sequentially(step.value, delay=20)
            if step.enter:
                await target.press("Enter")
        except Error as error:
            name = f"«{step.field}»" if step.field else "с курсором"
            raise _StepFailed(f"в поле {name} нельзя вписать текст ({_short(error)})") from error

    async def _screenshot(self, full_page: bool) -> str:
        """JPEG of the current tab in base64."""
        page = self.page
        try:
            if full_page:
                height = int(await page.evaluate("document.documentElement.scrollHeight"))
                if height > MAX_SHOT_HEIGHT:
                    width = page.viewport_size["width"] if page.viewport_size else 1366
                    clip: Any = {"x": 0, "y": 0, "width": width, "height": MAX_SHOT_HEIGHT}
                    data = await page.screenshot(
                        type="jpeg", quality=SHOT_QUALITY, full_page=True, clip=clip
                    )
                else:
                    data = await page.screenshot(type="jpeg", quality=SHOT_QUALITY, full_page=True)
            else:
                data = await page.screenshot(type="jpeg", quality=SHOT_QUALITY)
        except Error as error:
            raise _StepFailed(f"скриншот не получился ({_short(error)})") from error
        if len(data) > MAX_SHOT_SIZE:
            raise _StepFailed("страница слишком большая для скриншота")
        return base64.b64encode(data).decode()

    async def _error_shot(self) -> str:
        """Screenshot at the moment of an error; empty if even it fails."""
        try:
            return await self._screenshot(False)
        except _StepFailed:
            return ""


async def _find(candidates: list[Locator], nth: int, missing: str) -> Locator:
    """The ``nth`` visible element of the first way that finds enough, waiting for it.

    Raises:
        _StepFailed: Nothing in ``BROWSER__STEP_TIMEOUT``.
    """
    deadline = asyncio.get_running_loop().time() + settings.BROWSER.STEP_TIMEOUT
    seen = 0
    while True:
        for candidate in candidates:
            visible = candidate.filter(visible=True)
            try:
                count = await visible.count()
            except Error:
                count = 0
            if count >= nth:
                return visible.nth(nth - 1)
            seen = max(seen, count)
        if asyncio.get_running_loop().time() >= deadline:
            if seen:
                raise _StepFailed(f"{missing} под номером {nth}: их только {seen}")
            raise _StepFailed(missing)
        await asyncio.sleep(_POLL)


async def _safe_title(page: Page) -> str:
    try:
        return await page.title()
    except Error:
        return ""


async def _safe_text(page: Page) -> str:
    try:
        return (await page.inner_text("body", timeout=5000))[:MAX_TEXT]
    except Error:
        return ""


def _short(error: Error) -> str:
    """First line of an error of Playwright, without its call log."""
    return (error.message or str(error)).strip().splitlines()[0][:200]
