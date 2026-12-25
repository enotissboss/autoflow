"""Contract schemas ``Dashboard``, ``DayRuns``, ``Attention`` (v0.20): та же форма, что в базе."""

from allautimize.application.models.db.dashboard import Attention, Dashboard, DayRuns

__all__ = ["Dashboard", "DayRuns", "Attention"]
