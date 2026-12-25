"""Action ``crypto.wait_transfer``: pause the run until a transfer comes.

The run waits; every «check every» minutes the executor asks the explorer for transfers to the
address since the run started to wait (minus :data:`GRACE`) or since the moment given. The
first fitting transfer goes on through «Найден»; when the time is out — «Не найден». A transfer
is counted by one run of the automation only: two requests of the same amount never share one
transaction (as ``contour_transfer_flow`` of ggl-sheets-controler).
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any, ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    TIMEOUT_PORT,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    PollContext,
    PollingWaitBlock,
    Port,
    TriggerKind,
    WaitFor,
    choice_field,
    template_field,
)
from allautimize.application.blocks.crypto.base import ASSET_CHOICES, ExplorerKeys
from allautimize.application.blocks.telegram.wait_message import wait_minutes_field
from allautimize.application.blocks.values import TextValue, parse_number
from allautimize.application.models.app.crypto import (
    AssetSpec,
    Network,
    Transfer,
    detect_network,
    find_asset,
    tx_url,
)

__all__ = ["WaitTransfer", "WaitTransferSettings", "WaitTransferOutput", "FOUND_PORT"]

#: str: Port when a fitting transfer is found.
FOUND_PORT = "found"
#: timedelta: Transfers a little older than the wait count too: the screenshot may come after
#: the transfer (as ``SEARCH_GRACE_MS`` of ggl-sheets-controler).
GRACE = timedelta(minutes=2)
#: dict[str, str]: How the amount is compared → titles.
MATCHES = {"exact": "Точно (± допуск)", "at_least": "Не меньше (с учётом допуска)"}
#: dict[str, str]: Directions → titles.
DIRECTIONS = {"in": "Входящий (пришёл на адрес)", "out": "Исходящий (ушёл с адреса)"}


class WaitTransferSettings(ExplorerKeys):
    """Settings of ``crypto.wait_transfer``."""

    address: TextValue = template_field(
        "Адрес кошелька", min_length=1, examples=["{{ n2.data.wallet }}"]
    )
    asset: str = choice_field("Актив", ASSET_CHOICES, "USDT")
    amount: TextValue = template_field(
        "Сумма", default="", examples=["{{ n2.data.amount }}"], description="Пусто — любая"
    )
    match: str = choice_field("Как сравнивать сумму", MATCHES, "exact")
    tolerance: TextValue = template_field("Допуск суммы", default="0", examples=["0.01"])
    direction: str = choice_field("Перевод", DIRECTIONS, "in")
    since: TextValue = template_field(
        "Не раньше чем (необязательно)",
        default="",
        examples=["{{ n1.message.date }}"],
        description="Время ISO или unix; пусто — с начала ожидания минус 2 минуты",
    )
    check_every_minutes: int = Field(default=5, ge=1, le=60, title="Проверять каждые N минут")
    timeout_minutes: int = wait_minutes_field()

    @field_validator("amount", "tolerance")
    @classmethod
    def _number(cls, value: str) -> str:
        """A number or empty."""
        if value.strip() and parse_number(value) is None:
            raise ValueError("Ожидается число")
        return value


class WaitTransferOutput(BlockOutput):
    """Output of ``crypto.wait_transfer``; when the time is out the fields are empty."""

    found: bool = Field(title="Перевод найден")
    hash: str = Field(default="", title="Хэш транзакции")
    amount: float | None = Field(default=None, title="Сумма")
    asset: str = Field(default="", title="Актив")
    from_address: str = Field(default="", alias="from", title="Отправитель")
    to_address: str = Field(default="", alias="to", title="Получатель")
    time: str = Field(default="", title="Время (ISO)")
    url: str = Field(default="", title="Ссылка на обозреватель")


class WaitTransfer(PollingWaitBlock[WaitTransferSettings, WaitTransferOutput]):
    """Waits for a transfer to or from a wallet."""

    type: ClassVar[str] = "crypto.wait_transfer"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "tolerance",
            "since",
            "check_every_minutes",
        }
    )
    title: ClassVar[str] = "Ждать перевод"
    description: ClassVar[str] = (
        "Ставит автоматизацию на паузу, пока на кошелёк не придёт перевод нужной суммы: "
        "проверяет обозреватель каждые N минут. Выходы «Найден» и «Не найден»."
    )
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найден"),
        Port(TIMEOUT_PORT, "Не найден"),
    )
    Settings = WaitTransferSettings
    Output = WaitTransferOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"asset", "hash", "time", "url"})

    async def wait_for(self, settings: WaitTransferSettings, ctx: ExecutionContext) -> WaitFor:
        """Check the address, the asset and the key now; then the run pauses.

        Raises:
            FatalError: Unknown address, no such asset in its network, no key of the owner.
        """
        network, _ = self._target(settings)
        credential_id = settings.credential_for(network)
        await ctx.explorer(network, credential_id)  # FatalError if no key of the owner
        _since(settings.since, datetime.now(UTC))  # FatalError if the moment is not a time
        return WaitFor(
            TriggerKind.POLL,
            credential_id,
            timedelta(minutes=settings.timeout_minutes),
            timedelta(minutes=settings.check_every_minutes),
        )

    async def poll(
        self, settings: WaitTransferSettings, ctx: PollContext
    ) -> BlockResult[WaitTransferOutput] | None:
        """Ask the explorer once; the first fitting transfer not counted by another run.

        Raises:
            RetryableError: The explorer is unavailable.
            FatalError: The key is rejected.
        """
        network, asset = self._target(settings)
        explorer = await ctx.explorer(network, settings.credential_for(network))
        since = _since(settings.since, ctx.waiting_since - GRACE)
        transfers = await explorer.transfers(settings.address.strip(), asset, since)
        for transfer in sorted(transfers, key=lambda t: t.time):
            if self._fits(settings, transfer) and await ctx.claim(transfer.tx_hash):
                return BlockResult(self._output(network, asset, transfer), FOUND_PORT)
        return None

    def on_timeout(self, settings: WaitTransferSettings) -> BlockResult[WaitTransferOutput]:
        """No fitting transfer in time."""
        return BlockResult(WaitTransferOutput(found=False), TIMEOUT_PORT)

    @staticmethod
    def _target(settings: WaitTransferSettings) -> tuple[Network, AssetSpec]:
        """Network of the address and the asset in it.

        Raises:
            FatalError: Unknown address, or the network has no such asset.
        """
        network = detect_network(settings.address)
        if network is None:
            raise FatalError(f"Неизвестный формат адреса: «{settings.address.strip()[:80]}»")
        asset = find_asset(network, settings.asset)
        if asset is None:
            raise FatalError(f"В сети {network.value} нет актива «{settings.asset}»")
        return network, asset

    @staticmethod
    def _fits(settings: WaitTransferSettings, transfer: Transfer) -> bool:
        """Direction and amount of the settings."""
        if not transfer.success or transfer.incoming != (settings.direction == "in"):
            return False
        amount = parse_number(settings.amount)
        if amount is None:
            return True
        tolerance = abs(parse_number(settings.tolerance) or Decimal(0))
        if settings.match == "at_least":
            return transfer.amount >= amount - tolerance
        return abs(transfer.amount - amount) <= tolerance

    @staticmethod
    def _output(network: Network, asset: AssetSpec, transfer: Transfer) -> WaitTransferOutput:
        """Output for a found transfer."""
        data: dict[str, Any] = {
            "found": True,
            "hash": transfer.tx_hash,
            "amount": float(transfer.amount),
            "asset": asset.symbol,
            "from": transfer.from_address,
            "to": transfer.to_address,
            "time": transfer.time.isoformat(),
            "url": tx_url(network, transfer.tx_hash),
        }
        return WaitTransferOutput.model_validate(data)


def _since(value: str, default: datetime) -> datetime:
    """Moment of the setting «Не раньше чем»: ISO, unix seconds or milliseconds; empty — default.

    Raises:
        FatalError: The value is not a time.
    """
    text = value.strip()
    if not text:
        return default
    if text.isdigit():
        number = int(text)
        return datetime.fromtimestamp(number / 1000 if number > 10**12 else number, UTC)
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as error:
        raise FatalError(f"«Не раньше чем» — не время: «{text[:50]}»") from error
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)
