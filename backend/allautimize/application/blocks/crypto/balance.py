"""Action ``crypto.balance``: balances of wallets of TRON, Ethereum and Bitcoin.

A wallet is one address or a row of a sheet; each element keeps its row, so «Фильтр списка»
compares the balance with the limit of the same row: ``balance`` < ``row.Лимит``.
"""

from decimal import Decimal
from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    ChainExplorer,
    ExecutionContext,
    RetryPolicy,
)
from allautimize.application.blocks.crypto.base import (
    Explorers,
    Wallet,
    WalletsSettings,
    wallets_of,
)
from allautimize.application.models.app.crypto import AssetSpec, Network

__all__ = ["WalletBalance", "WalletBalanceSettings", "WalletBalanceOutput"]


class WalletBalanceSettings(WalletsSettings):
    """Settings of ``crypto.balance``."""


class WalletBalanceOutput(BlockOutput):
    """Output of ``crypto.balance``."""

    items: list[dict[str, Any]] = Field(
        title="Кошельки",
        description=(
            "address, network, asset, balance, url, error, row — "
            "{{ nX.items.0.balance }}, в «Фильтре списка» поле balance"
        ),
    )
    balance: float | None = Field(default=None, title="Баланс (если кошелёк один)")
    count: int = Field(title="Сколько кошельков")
    error_count: int = Field(title="Сколько не удалось проверить")


class WalletBalance(Block[WalletBalanceSettings, WalletBalanceOutput]):
    """Balances of wallets: USDT, USDC or the coin of the network."""

    type: ClassVar[str] = "crypto.balance"
    version: ClassVar[int] = 1
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Баланс кошелька"
    description: ClassVar[str] = (
        "Баланс одного кошелька или списка из таблицы: TRON (Tronscan), Ethereum (Etherscan), "
        "Bitcoin. Сеть определяется по адресу."
    )
    timeout: ClassVar[float] = 600.0
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=1)
    Settings = WalletBalanceSettings
    Output = WalletBalanceOutput

    @staticmethod
    async def _balance(
        explorer: ChainExplorer, wallet: Wallet, network: Network, asset: AssetSpec
    ) -> Decimal:
        return await explorer.balance(wallet.address, asset)

    async def run(
        self, settings: WalletBalanceSettings, ctx: ExecutionContext
    ) -> BlockResult[WalletBalanceOutput]:
        """Balance of every wallet; an error of a wallet goes to its element.

        Raises:
            FatalError: No address and no rows.
        """
        explorers = Explorers(ctx, settings)
        items: list[dict[str, Any]] = []
        for wallet in wallets_of(settings):
            item, value = await explorers.for_wallet(wallet, self._balance)
            item["balance"] = float(value) if value is not None else None
            items.append(item)
        errors = sum(1 for item in items if item["error"])
        first = items[0]["balance"] if len(items) == 1 else None
        return BlockResult(
            WalletBalanceOutput(items=items, balance=first, count=len(items), error_count=errors)
        )
