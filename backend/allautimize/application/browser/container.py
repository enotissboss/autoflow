"""DI of the ``browser`` process: the proxy, Chromium and the runner of scenarios."""

from dishka import Provider, Scope, provide

from allautimize.application.browser.pool import BrowserPool
from allautimize.application.browser.proxy import EgressProxy
from allautimize.application.browser.runner import ScenarioRunner
from allautimize.core.settings import settings

__all__ = ["BrowserProvider"]


class BrowserProvider(Provider):
    """One proxy, one Chromium and one runner per process (``Scope.APP``)."""

    pool = provide(BrowserPool, scope=Scope.APP)
    runner = provide(ScenarioRunner, scope=Scope.APP)

    @provide(scope=Scope.APP)
    def get_proxy(self) -> EgressProxy:
        """Checking proxy of Chromium on ``127.0.0.1``."""
        return EgressProxy(
            settings.BROWSER.PROXY_PORT, frozenset(settings.BROWSER.ALLOWED_PRIVATE_HOSTS)
        )
