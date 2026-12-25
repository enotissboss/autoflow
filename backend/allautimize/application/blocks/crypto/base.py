"""Base of the «Крипто» blocks: keys of the explorers, wallets of a node, a call per wallet.

One block works with addresses of all networks: the network is found by the form of the
address. A wallet is one address typed in the form or a row of a sheet with a column of
addresses; an error of one wallet goes to its element, not to the whole step, so a
failure of an explorer never looks like an empty wallet.
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar
from uuid import UUID

from pydantic import Field, model_validator

from allautimize.application.blocks.base import (
    BlockError,
    BlockSettings,
    ChainExplorer,
    ExecutionContext,
    FatalError,
    RetryableError,
    choice_field,
    credential_field,
    template_field,
)
from allautimize.application.blocks.credential_kinds import (
    ETHERSCAN_CREDENTIAL,
    TONAPI_CREDENTIAL,
    TRONSCAN_CREDENTIAL,
)
from allautimize.application.blocks.values import (
    ListValue,
    TextValue,
    as_text,
    get_path,
    list_template_field,
)
from allautimize.application.models.app.crypto import (
    AssetSpec,
    Network,
    address_url,
    detect_network,
    find_asset,
)

__all__ = [
    "TRONSCAN_CREDENTIAL",
    "ETHERSCAN_CREDENTIAL",
    "TONAPI_CREDENTIAL",
    "MAX_WALLETS",
    "ExplorerKeys",
    "WalletSource",
    "WalletsSettings",
    "Wallet",
    "Explorers",
    "wallets_of",
]

#: int: Most wallets of one node.
MAX_WALLETS = 200
#: dict[str, str]: Assets of the form → titles.
ASSET_CHOICES = {
    "native": "Монета сети (TRX / ETH / BTC / TON)",
    "USDT": "USDT (TRON, Ethereum, TON)",
    "USDC": "USDC (Ethereum)",
}
#: int: Attempts of one wallet after temporary errors of an explorer.
_ATTEMPTS = 3
#: float: Longest pause before a new attempt, seconds.
_MAX_PAUSE = 10.0

ResultT = TypeVar("ResultT")


class ExplorerKeys(BlockSettings):
    """Keys of the explorers: needed only for addresses of their networks; Bitcoin needs none,
    TON works without one (slower: the public limit).
    """

    tronscan_credential_id: str = credential_field(
        "Ключ Tronscan (для адресов TRON)", TRONSCAN_CREDENTIAL, default=""
    )
    etherscan_credential_id: str = credential_field(
        "Ключ Etherscan (для адресов Ethereum)", ETHERSCAN_CREDENTIAL, default=""
    )
    # Optional, so the versions stay (TZ-controls, этап 7).
    tonapi_credential_id: str = credential_field(
        "Ключ TonAPI (для адресов TON, необязательно)", TONAPI_CREDENTIAL, default=""
    )

    def credential_for(self, network: Network) -> UUID | None:
        """Credential of the explorer of a network (``None`` — not chosen, or Bitcoin)."""
        value = {
            Network.TRON: self.tronscan_credential_id,
            Network.ETHEREUM: self.etherscan_credential_id,
            Network.TON: self.tonapi_credential_id,
        }.get(network, "")
        try:
            return UUID(value.strip()) if value.strip() else None
        except ValueError as error:
            raise FatalError("Выберите подключение из списка") from error


class WalletSource(ExplorerKeys):
    """Wallets of a node: one address, or rows of a sheet with a column of addresses."""

    address: TextValue = template_field(
        "Адрес кошелька",
        default="",
        examples=["TQ…", "0x…", "bc1…", "UQ…"],
        description="T… / 0x… / bc1… / EQ…, UQ…",
    )
    rows: ListValue = list_template_field(
        "Или строки таблицы",
        default_factory=list,
        examples=["{{ n2.rows }}"],
        description="Строки блока «Прочитать диапазон» с заголовками",
    )
    address_field: str = Field(
        default="", max_length=200, title="Столбец с адресом", examples=["Кошелёк"]
    )

    @model_validator(mode="after")
    def _source(self) -> "WalletSource":
        """One address or rows with the column of addresses."""
        if self.rows and not self.address_field.strip():
            raise ValueError("Укажите столбец с адресом")
        if len(self.rows) > MAX_WALLETS:
            raise ValueError(f"Слишком много кошельков: {len(self.rows)} > {MAX_WALLETS}")
        return self


class WalletsSettings(WalletSource):
    """Wallets of a node and the asset of each one."""

    asset: str = choice_field("Актив", ASSET_CHOICES, "USDT")
    asset_field: str = Field(
        default="",
        max_length=200,
        title="Или столбец с активом",
        examples=["Валюта"],
        description="USDT / USD / USDC / TRX / ETH / BTC в строке; пусто — «Актив»",
    )


@dataclass(frozen=True)
class Wallet:
    """One wallet of a node.

    Attributes:
        address: Address as typed (spaces cut).
        asset_name: Asset of the wallet: of its row or of the form.
        row: Row of the sheet (``None`` — a typed address).
    """

    address: str
    asset_name: str
    row: Any = None


def wallets_of(settings: WalletSource) -> list[Wallet]:
    """Wallets of the settings; empty rows (no address) are skipped.

    Without the asset settings (checks of wallets) the asset is the coin of the network.

    Raises:
        FatalError: No address and no rows; a row has no such column.
    """
    default = settings.asset if isinstance(settings, WalletsSettings) else "native"
    asset_field = settings.asset_field.strip() if isinstance(settings, WalletsSettings) else ""
    if not settings.rows:
        if not settings.address.strip():
            raise FatalError("Укажите адрес кошелька или строки таблицы")
        return [Wallet(settings.address.strip(), default)]
    found: list[Wallet] = []
    for index, row in enumerate(settings.rows, start=1):
        try:
            address = as_text(get_path(row, settings.address_field)).strip()
            asset = default
            if asset_field:
                asset = as_text(get_path(row, asset_field)).strip() or default
        except FatalError as error:
            raise FatalError(f"Строка {index}: {error.message}") from error
        if address:
            found.append(Wallet(address, asset, row))
    return found


class Explorers:
    """Explorers of one node: one per network, made on first use; errors per wallet.

    A missing key of a network is an error of the wallets of that network only.
    """

    def __init__(self, ctx: ExecutionContext, keys: ExplorerKeys) -> None:
        """Init.

        Args:
            ctx: Context of the run.
            keys: Settings of the node with the keys.
        """
        self._ctx = ctx
        self._keys = keys
        self._made: dict[Network, ChainExplorer | FatalError] = {}

    async def get(self, network: Network) -> ChainExplorer:
        """Explorer of a network.

        Raises:
            FatalError: No key for the network, or it is not the owner's.
        """
        made = self._made.get(network)
        if made is None:
            try:
                made = await self._ctx.explorer(network, self._keys.credential_for(network))
            except FatalError as error:
                made = error
            self._made[network] = made
        if isinstance(made, FatalError):
            raise made
        return made

    async def for_wallet(
        self,
        wallet: Wallet,
        call: Callable[[ChainExplorer, Wallet, Network, AssetSpec], Awaitable[ResultT]],
    ) -> tuple[dict[str, Any], ResultT | None]:
        """Base element of a wallet and the result of a call of its explorer.

        Temporary errors are repeated a few times; what is left goes to ``error``.

        Returns:
            The element (``address``, ``network``, ``asset``, ``url``, ``row``, ``error``) and
            the result, ``None`` if there is an error.
        """
        item: dict[str, Any] = {
            "address": wallet.address,
            "network": "",
            "asset": wallet.asset_name,
            "url": "",
            "error": "",
            "row": wallet.row,
        }
        network = detect_network(wallet.address)
        if network is None:
            item["error"] = "Неизвестный формат адреса"
            return item, None
        item["network"] = network.value
        item["url"] = address_url(network, wallet.address)
        asset = find_asset(network, wallet.asset_name)
        if asset is None:
            item["error"] = f"В сети {network.value} нет актива «{wallet.asset_name}»"
            return item, None
        item["asset"] = asset.symbol
        try:
            explorer = await self.get(network)
            return item, await _with_retries(lambda: call(explorer, wallet, network, asset))
        except BlockError as error:
            item["error"] = error.message
            return item, None


async def _with_retries(call: Callable[[], Awaitable[ResultT]]) -> ResultT:
    """Call with a few attempts after temporary errors.

    Raises:
        BlockError: A permanent error, or temporary errors used up the attempts.
    """
    for attempt in range(1, _ATTEMPTS + 1):
        try:
            return await call()
        except RetryableError as error:
            if attempt == _ATTEMPTS:
                raise
            await asyncio.sleep(min(error.retry_after or 2.0 * attempt, _MAX_PAUSE))
    raise AssertionError("unreachable")
