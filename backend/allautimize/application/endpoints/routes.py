"""Global point for collected routers. __routes__ is a :class:`.Routes`
instance that contains all routers in your application."""

from allautimize.application.endpoints import system
from allautimize.application.endpoints.v1 import (
    admin,
    ai,
    auth,
    automations,
    blocks,
    collab,
    credentials,
    dashboard,
    executions,
    groups,
    templates,
)
from allautimize.core.models.core.routes import Routes

__all__ = [
    "__routes__",
]


__routes__ = Routes(
    routers=(
        system.router,
        auth.router,
        admin.router,
        blocks.router,
        automations.router,
        credentials.router,
        ai.router,
        dashboard.router,
        templates.router,
        executions.router,
        groups.router,
        groups.invites_router,
        collab.router,
    ),
)
