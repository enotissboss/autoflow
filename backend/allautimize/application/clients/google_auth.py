"""Access tokens of Google service accounts (OAuth 2.0 JWT bearer grant).

Only a signed JWT is sent, and only to the fixed Google token URL: ``token_uri`` of an
uploaded key is not used, so a key cannot point us elsewhere. Keys and tokens are never logged.
"""

import asyncio
import base64
import hashlib
import json
import time
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from allautimize.application.blocks.base import FatalError, RetryableError

__all__ = ["GOOGLE_TOKEN_URL", "GOOGLE_SCOPE", "google_assertion", "GoogleTokens"]

#: str: Google OAuth token endpoint.
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
#: str: Scope of the Google Sheets blocks.
GOOGLE_SCOPE = "https://www.googleapis.com/auth/spreadsheets"
#: int: A cached token is renewed this long before it expires, seconds.
_RENEW_BEFORE = 120


def _b64url(data: bytes) -> str:
    """Base64url without padding (JWT)."""
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def google_assertion(key: dict[str, Any]) -> str:
    """JWT signed by the private key of the service account (RS256).

    Raises:
        FatalError: The key is not an RSA key.
    """
    now = int(time.time())
    header = {"alg": "RS256", "typ": "JWT", "kid": key.get("private_key_id", "")}
    claims = {
        "iss": key["client_email"],
        "scope": GOOGLE_SCOPE,
        "aud": GOOGLE_TOKEN_URL,
        "iat": now,
        "exp": now + 600,
    }
    signing_input = ".".join(
        _b64url(json.dumps(part, separators=(",", ":")).encode()) for part in (header, claims)
    )
    private_key = serialization.load_pem_private_key(
        str(key["private_key"]).encode(), password=None
    )
    if not isinstance(private_key, rsa.RSAPrivateKey):
        raise FatalError("Ключ сервисного аккаунта должен быть RSA")
    signature = private_key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64url(signature)}"


class GoogleTokens:
    """Access tokens of the process, cached per key until shortly before they expire.

    ``Scope.APP``: one cache per process. The cache key is a hash of the key, so the key
    itself does not stay in one more place.
    """

    def __init__(self, http: httpx.AsyncClient, timeout: float) -> None:
        """Init.

        Args:
            http: HTTP client of the process.
            timeout: Timeout of the token request, seconds.
        """
        self._http = http
        self._timeout = timeout
        self._cache: dict[str, tuple[str, float]] = {}
        self._locks: dict[str, asyncio.Lock] = {}

    async def access_token(self, key: dict[str, Any]) -> str:
        """Token of the service account, from the cache or a new one.

        Raises:
            FatalError: Google does not accept the key.
            RetryableError: Google is unavailable.
        """
        cache_key = hashlib.sha256(
            f"{key.get('client_email')}:{key.get('private_key_id')}".encode()
        ).hexdigest()
        cached = self._cache.get(cache_key)
        if cached is not None and cached[1] > time.monotonic():
            return cached[0]
        async with self._locks.setdefault(cache_key, asyncio.Lock()):
            cached = self._cache.get(cache_key)
            if cached is not None and cached[1] > time.monotonic():
                return cached[0]
            token, lifetime = await self.request(key)
            self._cache[cache_key] = (token, time.monotonic() + max(lifetime - _RENEW_BEFORE, 0))
            return token

    async def request(self, key: dict[str, Any]) -> tuple[str, int]:
        """Ask Google for a new token.

        Returns:
            The token and its lifetime, seconds.

        Raises:
            FatalError: Google does not accept the key.
            RetryableError: Google is unavailable.
        """
        try:
            response = await self._http.post(
                GOOGLE_TOKEN_URL,
                data={
                    "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                    "assertion": google_assertion(key),
                },
                timeout=self._timeout,
            )
        except httpx.HTTPError as error:
            raise RetryableError("Google недоступен") from error
        if response.status_code == httpx.codes.OK:
            body = response.json()
            return str(body["access_token"]), int(body.get("expires_in", 3600))
        if response.status_code == httpx.codes.TOO_MANY_REQUESTS or response.status_code >= 500:
            raise RetryableError("Google недоступен")
        try:
            reason = str(response.json().get("error_description") or response.json().get("error"))
        except ValueError:
            reason = f"HTTP {response.status_code}"
        raise FatalError(f"Google не принял ключ: {reason}")
