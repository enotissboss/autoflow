"""Prometheus metrics of the executor (stage 13), served inside the docker network only."""

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, start_http_server

__all__ = ["ExecutorMetrics"]


class ExecutorMetrics:
    """Metrics of one executor process (``Scope.APP``): its own registry, no global state.

    Attributes:
        registry: Registry served by :meth:`serve`.
    """

    def __init__(self) -> None:
        """Init the metrics."""
        self.registry = CollectorRegistry()
        self._runs = Counter(
            "autoflow_runs_finished_total",
            "Finished runs by status.",
            ["status"],
            registry=self.registry,
        )
        self._steps = Histogram(
            "autoflow_step_duration_seconds",
            "Duration of steps by block type and status.",
            ["block_type", "status"],
            buckets=(0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 30, 60, 120),
            registry=self.registry,
        )
        self._triggers = Gauge(
            "autoflow_active_triggers",
            "Switched-on automations with a trigger.",
            registry=self.registry,
        )
        self._bots = Gauge(
            "autoflow_polled_bots", "Telegram bots polled by this instance.", registry=self.registry
        )

    def serve(self, port: int) -> None:
        """Serve ``/metrics`` on a port (a thread of prometheus_client)."""
        start_http_server(port, registry=self.registry)

    def run_finished(self, status: str) -> None:
        """A run finished (``success``/``failed``)."""
        self._runs.labels(status=status).inc()

    def step(self, block_type: str, status: str, seconds: float) -> None:
        """A step was saved."""
        self._steps.labels(block_type=block_type, status=status).observe(seconds)

    def set_active_triggers(self, count: int) -> None:
        """Switched-on automations in the index."""
        self._triggers.set(count)

    def set_polled_bots(self, count: int) -> None:
        """Bots this instance polls."""
        self._bots.set(count)
