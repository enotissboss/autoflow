"""Auth provider: used by the API and by the login bot process."""

from dishka import Provider, Scope, provide

from allautimize.application.auth.service import AuthService

__all__ = ["AuthProvider"]


class AuthProvider(Provider):
    """Provider of the auth service."""

    auth_service = provide(AuthService, scope=Scope.REQUEST)
