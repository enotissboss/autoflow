"""Handle Postgresql Query Exceptions."""

from functools import wraps
from typing import Any, Awaitable, Callable, TypeVar, cast

import asyncpg

from allautimize.core.models.exceptions.association.asyncpg import __asyncpg__
from allautimize.core.models.exceptions.repository import DriverError

__all__ = ["handle_exception"]

F = TypeVar("F", bound=Callable[..., Awaitable[Any]])


def handle_exception(func: F) -> F:
    """Decorator Catching Postgresql Query Exceptions of the asyncpg driver.

    Args:
        func:
            Async function that runs a query.

    Returns:
        The same function, translating driver errors.

    Raises:
        UniqueViolation: The query violates the domain uniqueness constraints
            of the database set.
        ForeignKeyViolation: The query references a missing row.
        DriverError: Any other error during execution query on a database.
    """

    @wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> Any:
        """Inner function. Catching Postgresql Query Exceptions.

        Args:
            *args:
                Positional arguments.
            **kwargs:
                Keyword arguments.

        Raises:
            UniqueViolation: The query violates the domain uniqueness constraints
                of the database set.
            ForeignKeyViolation: The query references a missing row.
            DriverError: Any other error during execution query on a database.

        Returns:
            Result of call function.
        """

        try:
            return await func(*args, **kwargs)
        except asyncpg.PostgresError as error:
            if exc := __asyncpg__.get(error.sqlstate):
                raise exc from error

            raise DriverError(details=str(error)) from error
        except (asyncpg.InterfaceError, OSError) as error:
            raise DriverError(details=str(error)) from error

    return cast(F, wrapper)
