"""Action ``crypto.transfers``: transfers of wallets — new since the last run or for a period.

«Новые с прошлого запуска» keeps a cursor per wallet in the state of the node: the time
of the newest transfer seen and the hashes seen near it. Each run reads from the cursor minus
:data:`OVERLAP` and skips the hashes seen: explorers report the time of a transaction a little
differently from call to call (blockchain.info — by tens of seconds), and an indexer may add a
transfer late. The first run of a wallet only remembers «now» — the history before it is not
reported (as ``red_wallet_tx`` of ggl-sheets-controler). A test run without a cursor shows the
last 24 hours and moves nothing.
"""

from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    ChainExplorer,
    ExecutionContext,
    FatalError,
    RetryPolicy,
    choice_field,
    template_field,
)
from allautimize.application.blocks.crypto.base import (
    Explorers,
    Wallet,
    WalletsSettings,
    wallets_of,
)
from allautimize.application.blocks.schedule.daily import DailyScheduleSettings
from allautimize.application.blocks.values import TextValue, get_path, parse_number
from allautimize.application.models.app.crypto import (
    AssetSpec,
    Network,
    Transfer,
    address_url,
    tx_url,
)

__all__ = ["WalletTransfers", "WalletTransfersSettings", "WalletTransfersOutput"]

#: dict[str, str]: Directions → titles.
DIRECTIONS = {"in": "Входящие", "out": "Исходящие", "any": "Все"}
#: dict[str, str]: Periods → titles.
PERIODS = {"new": "Новые с прошлого запуска", "minutes": "За последние N минут"}
#: timedelta: Period of a test run of a wallet without a cursor.
_TEST_PERIOD = timedelta(hours=24)
#: timedelta: How far before the cursor a run reads again (late or re-timed transfers).
OVERLAP = timedelta(minutes=10)
#: int: Most hashes kept in the cursor of a wallet.
_MAX_SEEN = 1000


class WalletTransfersSettings(WalletsSettings):
    """Settings of ``crypto.transfers``."""

    direction: str = choice_field("Направление", DIRECTIONS, "any")
    period: str = choice_field("Какие переводы", PERIODS, "new")
    minutes: int = Field(default=60, ge=1, le=7 * 24 * 60, title="N минут (для «За последние N»)")
    min_amount: TextValue = template_field(
        "Сумма не меньше", default="", examples=["1000"], description="Пусто — любая"
    )
    min_amount_field: str = Field(
        default="",
        max_length=200,
        title="Или столбец с минимальной суммой",
        examples=["Лимит"],
        description="Задан — «Сумма не меньше» берётся из строки",
    )
    timezone: str = Field(default="Europe/Moscow", title="Часовой пояс времени в тексте")

    @field_validator("timezone")
    @classmethod
    def _known_timezone(cls, value: str) -> str:
        """The time zone must be known to the IANA database."""
        return DailyScheduleSettings._known_timezone(value)


class WalletTransfersOutput(BlockOutput):
    """Output of ``crypto.transfers``."""

    items: list[dict[str, Any]] = Field(
        title="Переводы",
        description=(
            "address, network, asset, direction (in/out), amount, from, to, counterparty, hash, "
            "time, time_text, url, address_url, row"
        ),
    )
    count: int = Field(title="Сколько переводов")
    errors: list[dict[str, Any]] = Field(
        default_factory=list, title="Кошельки с ошибкой: address, error, row"
    )
    error_count: int = Field(default=0, title="Сколько кошельков не удалось проверить")
    first_run: bool = Field(
        default=False, title="Первый запуск: кошельки только запомнены, переводов нет"
    )


class WalletTransfers(Block[WalletTransfersSettings, WalletTransfersOutput]):
    """Transfers of wallets of TRON, Ethereum and Bitcoin."""

    type: ClassVar[str] = "crypto.transfers"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "asset_field",
            "min_amount",
            "min_amount_field",
            "timezone",
        }
    )
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Переводы кошелька"
    description: ClassVar[str] = (
        "Входящие и исходящие переводы кошельков: новые с прошлого запуска или за последние "
        "N минут, не меньше суммы — например, из столбца «Лимит» таблицы."
    )
    timeout: ClassVar[float] = 600.0
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=1)
    Settings = WalletTransfersSettings
    Output = WalletTransfersOutput
    # Переводы и ошибки по кошелькам — без адресов (свой, отправитель, получатель) и строки таблицы.
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "items[].network",
            "items[].asset",
            "items[].direction",
            "items[].hash",
            "items[].time",
            "items[].time_text",
            "items[].url",
            "errors[].error",
        }
    )

    async def run(
        self, settings: WalletTransfersSettings, ctx: ExecutionContext
    ) -> BlockResult[WalletTransfersOutput]:
        """Transfers of every wallet since its cursor (or for the period), filtered.

        Raises:
            FatalError: No address and no rows; a row has no column of the minimum.
        """
        now = datetime.now(UTC)
        new_only = settings.period == "new"
        cursors: dict[str, Any] = ((await ctx.load_state()) or {}).get("cursors", {})
        next_cursors: dict[str, Any] = {}
        explorers = Explorers(ctx, settings)
        items: list[dict[str, Any]] = []
        errors: list[dict[str, Any]] = []
        first_run = False
        for wallet in wallets_of(settings):
            key = f"{wallet.address}:{wallet.asset_name.upper()}"
            cursor = cursors.get(key)
            if new_only and cursor is None and not ctx.is_test:
                next_cursors[key] = {"time": now.isoformat(), "start": now.isoformat(), "seen": {}}
                first_run = True
                continue
            since = self._since(settings, cursor, now)

            async def fetch(
                explorer: ChainExplorer, w: Wallet, network: Network, asset: AssetSpec
            ) -> list[Transfer]:
                return await explorer.transfers(w.address, asset, since)

            base, transfers = await explorers.for_wallet(wallet, fetch)
            if transfers is None:
                errors.append(
                    {"address": wallet.address, "error": base["error"], "row": wallet.row}
                )
                if cursor is not None:
                    next_cursors[key] = cursor  # an error does not move the cursor
                continue
            seen: dict[str, str] = dict(cursor.get("seen", {})) if cursor else {}
            fresh = [t for t in transfers if t.success and t.tx_hash not in seen]
            next_cursors[key] = self._next_cursor(cursor, fresh, now)
            minimum = self._minimum(settings, wallet)
            for transfer in fresh:
                if self._fits(settings, transfer, minimum):
                    items.append(self._item(settings, base, wallet, transfer))
        if new_only:
            ctx.save_state({"cursors": next_cursors})
        items.sort(key=lambda item: item["time"])
        return BlockResult(
            WalletTransfersOutput(
                items=items,
                count=len(items),
                errors=errors,
                error_count=len(errors),
                first_run=first_run,
            )
        )

    @staticmethod
    def _since(
        settings: WalletTransfersSettings, cursor: dict[str, Any] | None, now: datetime
    ) -> datetime:
        """Start of the period: the cursor, N minutes ago, or 24 hours for a test run."""
        if settings.period == "minutes":
            return now - timedelta(minutes=settings.minutes)
        if cursor is None:
            return now - _TEST_PERIOD
        since = datetime.fromisoformat(str(cursor["time"])) - OVERLAP
        # Never before the first run of the wallet: the history before it is not reported.
        start = cursor.get("start")
        return max(since, datetime.fromisoformat(str(start))) if start else since

    @staticmethod
    def _next_cursor(
        cursor: dict[str, Any] | None, fresh: list[Transfer], now: datetime
    ) -> dict[str, Any]:
        """Newest moment seen (at least now − OVERLAP) and the hashes seen near it."""
        if cursor is None:
            cursor = {"time": now.isoformat(), "seen": {}}  # a test run: not saved
        # A quiet wallet moves its cursor too (to now − OVERLAP), so a run never reads far back.
        moments = [datetime.fromisoformat(str(cursor["time"])), now - OVERLAP]
        newest = max([*moments, *(t.time for t in fresh)])
        seen: dict[str, str] = {
            **cursor.get("seen", {}),
            **{t.tx_hash: t.time.isoformat() for t in fresh},
        }
        border = newest - 2 * OVERLAP
        kept = sorted(
            ((h, at) for h, at in seen.items() if datetime.fromisoformat(at) >= border),
            key=lambda pair: pair[1],
        )[-_MAX_SEEN:]
        result: dict[str, Any] = {"time": newest.isoformat(), "seen": dict(kept)}
        if cursor.get("start"):
            result["start"] = cursor["start"]
        return result

    @staticmethod
    def _minimum(settings: WalletTransfersSettings, wallet: Wallet) -> Any:
        """Smallest amount for the wallet: of its row or of the form; ``None`` — any.

        Raises:
            FatalError: The row has no such column, or it is not a number.
        """
        raw: Any = settings.min_amount
        if settings.min_amount_field.strip() and wallet.row is not None:
            raw = get_path(wallet.row, settings.min_amount_field)
        if raw is None or str(raw).strip() == "":
            return None
        number = parse_number(raw)
        if number is None:
            raise FatalError(f"Минимальная сумма — не число: «{raw}» ({wallet.address})")
        return number

    @staticmethod
    def _fits(settings: WalletTransfersSettings, transfer: Transfer, minimum: Any) -> bool:
        """Direction and amount of the settings."""
        if settings.direction == "in" and not transfer.incoming:
            return False
        if settings.direction == "out" and transfer.incoming:
            return False
        return minimum is None or transfer.amount >= minimum

    @staticmethod
    def _item(
        settings: WalletTransfersSettings,
        base: dict[str, Any],
        wallet: Wallet,
        transfer: Transfer,
    ) -> dict[str, Any]:
        """Element of the output for a transfer."""
        network = Network(base["network"])
        local = transfer.time.astimezone(ZoneInfo(settings.timezone))
        return {
            "address": wallet.address,
            "network": base["network"],
            "asset": base["asset"],
            "direction": "in" if transfer.incoming else "out",
            "amount": float(transfer.amount),
            "from": transfer.from_address,
            "to": transfer.to_address,
            "counterparty": transfer.from_address if transfer.incoming else transfer.to_address,
            "hash": transfer.tx_hash,
            "time": transfer.time.isoformat(),
            "time_text": local.strftime("%d.%m.%Y %H:%M"),
            "url": tx_url(network, transfer.tx_hash),
            "address_url": address_url(network, wallet.address),
            "row": wallet.row,
        }
