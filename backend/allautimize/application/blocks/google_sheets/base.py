"""Base of the Google Sheets blocks: the service account credential and the spreadsheet id."""

import re
from abc import abstractmethod
from typing import ClassVar, TypeVar
from uuid import UUID

from pydantic import field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    SheetsClient,
    credential_field,
    template_field,
)

__all__ = [
    "GOOGLE_SERVICE_ACCOUNT_CREDENTIAL",
    "GoogleSheetsSettings",
    "GoogleSheetsBlock",
    "spreadsheet_id_of",
]

#: str: Type of the credential with a Google service account key.
GOOGLE_SERVICE_ACCOUNT_CREDENTIAL = "google_service_account"
#: re.Pattern: Id of a spreadsheet in its link ``…/spreadsheets/d/<id>/edit``.
_LINK = re.compile(r"/spreadsheets/d/([A-Za-z0-9_-]+)")
#: re.Pattern: A bare id of a spreadsheet.
_ID = re.compile(r"^[A-Za-z0-9_-]{20,}$")


def spreadsheet_id_of(value: str) -> str:
    """Id of a spreadsheet from its link or the id itself.

    Raises:
        ValueError: Neither a link to a spreadsheet nor its id.
    """
    value = value.strip()
    found = _LINK.search(value)
    if found:
        return found.group(1)
    if _ID.match(value):
        return value
    raise ValueError("Вставьте ссылку на таблицу Google или её ID")


class GoogleSheetsSettings(BlockSettings):
    """Settings of every Google Sheets block: the service account and the spreadsheet."""

    credential_id: UUID = credential_field("Сервисный аккаунт Google")
    spreadsheet: str = template_field(
        "Таблица (ссылка или ID)",
        min_length=1,
        examples=["https://docs.google.com/spreadsheets/d/1AbC…/edit"],
        description="Откройте таблице доступ (Редактор) для client_email сервисного аккаунта",
    )

    @field_validator("spreadsheet")
    @classmethod
    def _spreadsheet(cls, value: str) -> str:
        if "{{" not in value:  # a template is checked after substitution, at the run
            spreadsheet_id_of(value)
        return value

    @property
    def spreadsheet_id(self) -> str:
        """Id of the spreadsheet."""
        return spreadsheet_id_of(self.spreadsheet)


SheetsSettingsT = TypeVar("SheetsSettingsT", bound=GoogleSheetsSettings)
SheetsOutputT = TypeVar("SheetsOutputT", bound=BlockOutput)


class GoogleSheetsBlock(Block[SheetsSettingsT, SheetsOutputT]):
    """Action with the spreadsheets of a service account credential."""

    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    credential_type: ClassVar[str | None] = GOOGLE_SERVICE_ACCOUNT_CREDENTIAL
    timeout: ClassVar[float] = 45.0

    async def run(
        self, settings: SheetsSettingsT, ctx: ExecutionContext
    ) -> BlockResult[SheetsOutputT]:
        """Get the sheets of the credential and call them.

        Raises:
            RetryableError: Google is unavailable.
            FatalError: No such credential, no access, wrong spreadsheet or range.
        """
        sheets = await ctx.google_sheets(settings.credential_id)
        return await self.call(sheets, settings)

    @abstractmethod
    async def call(
        self, sheets: SheetsClient, settings: SheetsSettingsT
    ) -> BlockResult[SheetsOutputT]:
        """One function of Google Sheets.

        Args:
            sheets: Sheets of ``settings.credential_id``.
            settings: Settings of the node after templates.
        """
