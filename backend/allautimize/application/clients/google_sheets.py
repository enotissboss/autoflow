"""Google Sheets API v4 through httpx (no Google SDK, stage 11)."""

from typing import Any
from urllib.parse import quote

import httpx

from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.clients.google_auth import GoogleTokens

__all__ = ["GoogleSheetsClient", "SHEETS_TIMEOUT"]

#: str: Base URL of the spreadsheets.
_API = "https://sheets.googleapis.com/v4/spreadsheets"
#: float: Timeout of one request to Google, seconds.
SHEETS_TIMEOUT = 20.0


class GoogleSheetsClient:
    """Reads and appends values of spreadsheets on behalf of a service account.

    ``Scope.APP``: one HTTP client and one token cache per process. Errors become block
    errors: 429/5xx/network — :class:`RetryableError`, other answers — :class:`FatalError`
    with a text for the user.
    """

    def __init__(self, http: httpx.AsyncClient, tokens: GoogleTokens) -> None:
        """Init.

        Args:
            http: HTTP client of the process.
            tokens: Access tokens of the service accounts.
        """
        self._http = http
        self._tokens = tokens

    async def read_range(
        self, key: dict[str, Any], spreadsheet_id: str, range_: str
    ) -> list[list[str]]:
        """Values of a range as shown in the sheet (formatted), rows of cells.

        Args:
            key: JSON key of the service account.
            spreadsheet_id: Id of the spreadsheet.
            range_: A1 range, e.g. ``Лист1!A1:C10``.
        """
        body = await self._call(
            key,
            "GET",
            f"{_API}/{quote(spreadsheet_id, safe='')}/values/{quote(range_, safe='')}",
            params={"valueRenderOption": "FORMATTED_VALUE", "majorDimension": "ROWS"},
        )
        rows: list[list[Any]] = body.get("values") or []
        return [[str(cell) for cell in row] for row in rows]

    async def spreadsheet_title(self, key: dict[str, Any], spreadsheet_id: str) -> str:
        """Title of a spreadsheet: the service account can open it.

        Raises:
            FatalError: No access or no such spreadsheet (text for the user).
            RetryableError: Google is unavailable.
        """
        body = await self._call(
            key,
            "GET",
            f"{_API}/{quote(spreadsheet_id, safe='')}",
            params={"fields": "properties.title"},
        )
        return str((body.get("properties") or {}).get("title", ""))

    async def append_row(
        self, key: dict[str, Any], spreadsheet_id: str, sheet: str, values: list[str]
    ) -> str:
        """Append a row after the table of a sheet; values are entered as by a user.

        Returns:
            A1 range of the appended row.
        """
        target = f"'{sheet.replace(chr(39), chr(39) * 2)}'!A1" if sheet else "A1"
        body = await self._call(
            key,
            "POST",
            f"{_API}/{quote(spreadsheet_id, safe='')}/values/{quote(target, safe='')}:append",
            params={"valueInputOption": "USER_ENTERED", "insertDataOption": "INSERT_ROWS"},
            json={"values": [values]},
        )
        return str((body.get("updates") or {}).get("updatedRange", ""))

    async def update_values(
        self, key: dict[str, Any], spreadsheet_id: str, range_: str, values: list[list[str]]
    ) -> str:
        """Write values into a range, entered as by a user.

        Returns:
            A1 range that was updated.
        """
        body = await self._call(
            key,
            "PUT",
            f"{_API}/{quote(spreadsheet_id, safe='')}/values/{quote(range_, safe='')}",
            params={"valueInputOption": "USER_ENTERED"},
            json={"values": values},
        )
        return str(body.get("updatedRange", ""))

    async def delete_row(
        self, key: dict[str, Any], spreadsheet_id: str, sheet: str, row_number: int
    ) -> None:
        """Delete a row of a sheet (1 — the first row); empty sheet — the first sheet.

        Raises:
            FatalError: No such sheet.
        """
        info = await self._call(
            key,
            "GET",
            f"{_API}/{quote(spreadsheet_id, safe='')}",
            params={"fields": "sheets.properties(sheetId,title)"},
        )
        sheets = [s.get("properties", {}) for s in info.get("sheets") or []]
        found = next((s for s in sheets if not sheet or s.get("title") == sheet), None)
        if found is None:
            raise FatalError(f"Нет листа «{sheet}»")
        dimension = {
            "sheetId": found.get("sheetId", 0),
            "dimension": "ROWS",
            "startIndex": row_number - 1,
            "endIndex": row_number,
        }
        await self._call(
            key,
            "POST",
            f"{_API}/{quote(spreadsheet_id, safe='')}:batchUpdate",
            json={"requests": [{"deleteDimension": {"range": dimension}}]},
        )

    async def _call(
        self, key: dict[str, Any], method: str, url: str, **kwargs: Any
    ) -> dict[str, Any]:
        """Request with the token of the key; errors become block errors."""
        token = await self._tokens.access_token(key)
        try:
            response = await self._http.request(
                method,
                url,
                headers={"Authorization": f"Bearer {token}"},
                timeout=SHEETS_TIMEOUT,
                **kwargs,
            )
        except httpx.HTTPError as error:
            raise RetryableError("Google Таблицы недоступны") from error
        if response.is_success:
            result: dict[str, Any] = response.json()
            return result
        raise self._error(response, str(key.get("client_email", "")))

    @staticmethod
    def _error(response: httpx.Response, client_email: str) -> Exception:
        """Block error for an answer of Google."""
        code = response.status_code
        if code == httpx.codes.TOO_MANY_REQUESTS or code >= 500:
            retry_after = response.headers.get("Retry-After")
            return RetryableError(
                "Google Таблицы перегружены, повторим позже",
                retry_after=float(retry_after) if retry_after and retry_after.isdigit() else None,
            )
        try:
            message = str(response.json()["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = f"HTTP {code}"
        if code in (httpx.codes.UNAUTHORIZED, httpx.codes.FORBIDDEN):
            return FatalError(
                "Нет доступа к таблице: откройте её (Настройки доступа → Редактор) "
                f"для {client_email}"
            )
        if code == httpx.codes.NOT_FOUND:
            return FatalError("Таблица не найдена — проверьте ссылку или ID")
        if "Unable to parse range" in message:
            return FatalError(f"Неверный диапазон или лист: {message.split(':', 1)[-1].strip()}")
        return FatalError(f"Google Таблицы: {message}")
