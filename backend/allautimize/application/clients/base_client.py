import hashlib
import hmac
import json
from typing import Any, Literal

import httpx
import pydantic
from pydantic.types import SecretStr
from starlette import status

from allautimize.core.logger import get_logger
from allautimize.core.models.base import BaseModel
from allautimize.core.models.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    UnAuthorized,
)
from allautimize.core.models.exceptions.client import BadRequestFromClient, BaseExceptionFromClient

__all__ = ["BaseClient"]


class BaseClient:
    """Request to API with HMAC encryption or X-ACCESS-TOKEN header authentication."""

    client_name: str
    token: pydantic.SecretStr
    hmac_encrypt_key: pydantic.SecretStr
    url: pydantic.AnyUrl

    def __init__(self):
        self.client_name = self.__class__.__name__
        self._logger = get_logger(__name__)

    def _encrypt(self, model: Any, digestmod: hashlib = hashlib.sha256) -> SecretStr:  # type: ignore # noqa
        input_hmac = hmac.new(
            key=self.hmac_encrypt_key.get_secret_value().encode("utf-8"),
            msg=self.__parse_data_to_encrypt(model),
            digestmod=digestmod,
        ).hexdigest()
        return SecretStr(input_hmac)

    @staticmethod
    def __parse_data_to_encrypt(model: Any) -> bytes:
        if isinstance(model, BaseModel):
            return json.dumps(
                model.to_dict(show_secrets=True, none_allowed=False),
            ).encode("utf-8")
        elif isinstance(model, str):
            return model.replace("'", '"').encode("utf-8")
        else:
            raise ValueError("We can't change anything in this type.")

    def _get_default_headers(self) -> dict:
        return {"X-ACCESS-TOKEN": self.token.get_secret_value()}

    @staticmethod
    def normalize_path(url: str, path: str | None) -> str:
        if path is None:
            return url

        if path.startswith("/"):
            path = path[1:]

        if url.endswith("/"):
            url = url[:-1]

        return f"{url}/{path}"

    async def do_request(  # type: ignore
        self,
        method: Literal["GET", "POST", "DELETE", "PATCH", "PUT"],
        path: str | None = None,
        headers: dict | None = None,
        verify: bool = True,
        timeout: float = 5.0,
        **kwargs: dict,
    ) -> httpx.Response | None:
        if headers is None:
            headers = self._get_default_headers()

        full_path = self.normalize_path(str(self.url), path)

        try:
            async with httpx.AsyncClient(
                headers=headers,
                verify=verify,
                timeout=timeout,
            ) as client:
                response = await client.request(
                    method=method,
                    url=full_path,
                    timeout=timeout,
                    **kwargs,
                )
                return self.handle_response(response)
        except httpx.ConnectError as ex:
            self.handle_connection_error(ex)
        except httpx.HTTPError as ex:
            self.handle_client_error(ex)

    def handle_connection_error(self, ex: Exception) -> None:
        self._logger.exception(
            "Error while connection request, client = %s.",
            self.client_name,
            exc_info=ex,
        )
        raise BaseExceptionFromClient from ex

    def handle_client_error(self, ex: Exception) -> None:
        self._logger.exception(
            "Error while sending request, client = %s.",
            self.client_name,
            exc_info=ex,
        )
        raise BaseExceptionFromClient from ex

    @staticmethod
    def handle_response(response: httpx.Response) -> httpx.Response:
        http_status = response.status_code

        if response.is_success:
            return response

        error_map = {
            status.HTTP_404_NOT_FOUND: NotFoundError,
            status.HTTP_401_UNAUTHORIZED: UnAuthorized,
            status.HTTP_403_FORBIDDEN: ForbiddenError,
            status.HTTP_409_CONFLICT: ConflictError,
            status.HTTP_400_BAD_REQUEST: BadRequestFromClient,
        }

        if http_status in error_map:
            raise error_map[http_status]
        else:
            raise BaseExceptionFromClient
