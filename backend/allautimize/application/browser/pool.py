"""One Chromium of the ``browser`` process; a clean context (no cookies) for every scenario."""

import asyncio
import contextlib

from playwright.async_api import Browser, BrowserContext, Playwright, async_playwright

from allautimize.application.browser.proxy import EgressProxy
from allautimize.core.logger import get_logger

__all__ = ["BrowserPool"]

logger = get_logger(__name__)

#: dict[str, int]: Size of the window.
VIEWPORT = {"width": 1366, "height": 768}


class BrowserPool:
    """Chromium behind the checking proxy; started again if it crashed."""

    def __init__(self, proxy: EgressProxy) -> None:
        """Init.

        Args:
            proxy: Checking proxy every request of Chromium goes through.
        """
        self._proxy = proxy
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._lock = asyncio.Lock()

    async def start(self) -> None:
        """Start Playwright and Chromium."""
        async with self._lock:
            await self._launch()

    async def stop(self) -> None:
        """Close Chromium and Playwright."""
        async with self._lock:
            if self._browser is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self._browser.close(), 15)
                self._browser = None
            if self._playwright is not None:
                with contextlib.suppress(Exception):
                    await asyncio.wait_for(self._playwright.stop(), 10)
                self._playwright = None

    async def context(self) -> BrowserContext:
        """A clean context: no cookies or storage of other scenarios, downloads off."""
        async with self._lock:
            if self._browser is None or not self._browser.is_connected():
                await self._launch()
            assert self._browser is not None
            browser = self._browser
        version = browser.version
        return await browser.new_context(
            viewport=VIEWPORT,  # type: ignore[arg-type]
            locale="ru-RU",
            timezone_id="Europe/Moscow",
            accept_downloads=False,
            service_workers="block",
            user_agent=(
                "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) "
                f"Chrome/{version} Safari/537.36"
            ),
        )

    async def _launch(self) -> None:
        """Start Chromium (under the lock)."""
        if self._playwright is None:
            self._playwright = await async_playwright().start()
        if self._browser is not None:
            with contextlib.suppress(Exception):
                await self._browser.close()
        self._browser = await self._playwright.chromium.launch(
            headless=True,
            # Every request through the checking proxy; «<-loopback>»: localhost too (refused).
            # Only this option: Playwright overrides --proxy-* flags passed in ``args``.
            proxy={"server": f"http://127.0.0.1:{self._proxy.port}", "bypass": "<-loopback>"},
            args=[
                "--disable-quic",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--webrtc-ip-handling-policy=disable_non_proxied_udp",
                "--disable-dev-shm-usage",
                "--disable-gpu",
                "--disable-extensions",
            ],
        )
        logger.info("Chromium started.", extra={"context": {"version": self._browser.version}})
