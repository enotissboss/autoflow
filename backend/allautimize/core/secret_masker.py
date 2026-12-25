"""Masking of secrets and truncation of large bodies before logging."""

import json
from collections.abc import Mapping
from typing import Any

__all__ = ["SecretMasker"]


class SecretMasker:
    """Prepares request data (headers, query, body) for logs.

    Values of secret keys are replaced with ``MASK`` at any nesting level,
    and serialized data longer than ``max_length`` is cut.

    Examples:
        ::

            >>> masker = SecretMasker(max_length=4096)
            >>> masker.mask({"user": "ivan", "password": "123"})
            {'user': 'ivan', 'password': '***'}
    """

    #: str: What is written instead of a secret.
    MASK = "***"
    #: frozenset[str]: A key is secret if it contains one of these parts (case-insensitive):
    #: ``authorization``, ``cookie``/``set-cookie``, ``password``, ``x-api-token``,
    #: ``access_token``…
    SECRET_KEY_PARTS: frozenset[str] = frozenset(
        {"authorization", "cookie", "password", "token", "secret"},
    )
    #: frozenset[str]: Keys that are secret only as a whole: ``data`` of credentials.
    SECRET_KEYS: frozenset[str] = frozenset({"data"})

    def __init__(self, max_length: int = 4096) -> None:
        """Init masker.

        Args:
            max_length: Max length of serialized data in logs, characters.
        """
        self._max_length = max_length

    def is_secret(self, key: str) -> bool:
        """Check whether the value of the key must not get into logs.

        Args:
            key: Key of a header, query parameter or body field.

        Returns:
            ``True`` if the value is secret.
        """
        lowered = key.lower()
        return lowered in self.SECRET_KEYS or any(part in lowered for part in self.SECRET_KEY_PARTS)

    def mask(self, value: Any) -> Any:  # Any: data of any request body
        """Replace values of secret keys at any nesting level.

        Args:
            value: Headers, query or parsed body.

        Returns:
            Copy of ``value`` with masked secrets.
        """
        if isinstance(value, Mapping):
            return {
                key: self.MASK if self.is_secret(str(key)) else self.mask(item)
                for key, item in value.items()
            }
        if isinstance(value, list | tuple):
            return [self.mask(item) for item in value]
        return value

    def truncate(self, value: Any) -> Any:  # Any: data of any request body
        """Cut data that is too large for logs.

        Args:
            value: Already masked data.

        Returns:
            ``value`` itself, or the start of its JSON with a note if it is too long.
        """
        serialized = json.dumps(value, ensure_ascii=False, default=str)
        if len(serialized) <= self._max_length:
            return value
        return f"{serialized[: self._max_length]}… (truncated, {len(serialized)} chars)"

    def prepare(self, value: Any) -> Any:  # Any: data of any request body
        """Mask secrets and truncate.

        Args:
            value: Headers, query or parsed body.

        Returns:
            Data that is safe to log.
        """
        return self.truncate(self.mask(value))
