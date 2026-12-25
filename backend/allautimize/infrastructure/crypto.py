"""Encryption of credential secrets (Fernet, key ``CREDENTIALS_KEY``).

One symmetric key for the API (encrypts on create, decrypts for ``/credentials/{id}/test``)
and the executor (decrypts for runs). The key is kept apart from database backups
(docs/development-plan.md, stage 12): without it the ``credentials`` table is useless.

New key::

    python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
"""

import json
from typing import Any

from cryptography.fernet import Fernet, InvalidToken
from dishka import Provider, Scope, provide
from pydantic import SecretStr

from allautimize.core.settings import settings

__all__ = ["SecretBox", "SecretDecryptError", "CryptoProvider"]


class SecretDecryptError(Exception):
    """The secret cannot be decrypted: another key or damaged data."""


class SecretBox:
    """Encrypts and decrypts secrets of credentials (JSON objects)."""

    def __init__(self, key: SecretStr) -> None:
        """Init box.

        Args:
            key: Fernet key: 32 bytes in url-safe base64.

        Raises:
            RuntimeError: The key is not set or is not a Fernet key.
        """
        raw = key.get_secret_value()
        if not raw:
            raise RuntimeError("CREDENTIALS_KEY is not set: credentials cannot be encrypted.")
        try:
            self._fernet = Fernet(raw.encode())
        except ValueError as error:
            raise RuntimeError("CREDENTIALS_KEY is not a valid Fernet key.") from error

    def encrypt(self, data: dict[str, Any]) -> bytes:
        """Encrypt a secret.

        Args:
            data: Secret fields with plain values.

        Returns:
            Token for ``credentials.data_encrypted``.
        """
        return self._fernet.encrypt(json.dumps(data, ensure_ascii=False).encode())

    def decrypt(self, token: bytes) -> dict[str, Any]:
        """Decrypt a secret.

        Raises:
            SecretDecryptError: The key does not fit or the data are damaged.
        """
        try:
            data: dict[str, Any] = json.loads(self._fernet.decrypt(token))
        except InvalidToken as error:
            raise SecretDecryptError(
                "The secret cannot be decrypted with CREDENTIALS_KEY."
            ) from error
        return data


class CryptoProvider(Provider):
    """Box of the process.

    Created on first use: a process that does not touch credentials works without the key.
    """

    @provide(scope=Scope.APP)
    def get_secret_box(self) -> SecretBox:
        """Box with ``CREDENTIALS_KEY``."""
        return SecretBox(settings.CREDENTIALS_KEY)
