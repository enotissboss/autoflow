"""Here you can pass the postgres error codes (SQLSTATE) with association python
exceptions.

Codes: https://www.postgresql.org/docs/16/errcodes-appendix.html
"""

from allautimize.core.models.base import BaseAPIException
from allautimize.core.models.exceptions import repository

__all__ = ["__asyncpg__"]


#: dict[str, type[BaseAPIException]]: SQLSTATE of ``asyncpg.PostgresError`` → API exception.
__asyncpg__: dict[str, type[BaseAPIException]] = {
    "23505": repository.UniqueViolation,  # unique_violation
    "23503": repository.ForeignKeyViolation,  # foreign_key_violation
}
