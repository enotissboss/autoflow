"""Action ``crypto.wallet_check``: multisig of TRON wallets, USDT blacklist.

As ``multisig_check`` and ``usdt_freeze_control`` of ggl-sheets-controler: a failure of the
explorer is an ``error`` of the element, never «no multisig» or «not frozen».
"""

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
    choice_field,
)
from allautimize.application.blocks.crypto.base import Explorers, Wallet, WalletSource, wallets_of
from allautimize.application.models.app.crypto import AssetSpec, Network

__all__ = ["WalletCheck", "WalletCheckSettings", "WalletCheckOutput"]

#: dict[str, str]: Checks → titles.
CHECKS = {
    "multisig": "Мультисиг: сколько подписантов (TRON)",
    "usdt_blacklist": "USDT заморожены Tether (TRON, Ethereum)",
}


class WalletCheckSettings(WalletSource):
    """Settings of ``crypto.wallet_check``."""

    check: str = choice_field("Проверка", CHECKS, "multisig")


class WalletCheckOutput(BlockOutput):
    """Output of ``crypto.wallet_check``."""

    items: list[dict[str, Any]] = Field(
        title="Кошельки",
        description="address, network, url, error, row и signers (мультисиг) или blacklisted",
    )
    count: int = Field(title="Сколько кошельков")
    error_count: int = Field(title="Сколько не удалось проверить")


class WalletCheck(Block[WalletCheckSettings, WalletCheckOutput]):
    """Checks wallets: multisig of TRON, USDT blacklist."""

    type: ClassVar[str] = "crypto.wallet_check"
    version: ClassVar[int] = 1
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Проверка кошелька"
    description: ClassVar[str] = (
        "Мультисиг кошельков TRON (число подписантов Owner Permission) или заморозка USDT "
        "(чёрный список Tether) — для одного кошелька или списка из таблицы."
    )
    timeout: ClassVar[float] = 600.0
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=1)
    Settings = WalletCheckSettings
    Output = WalletCheckOutput
    # Какой кошелёк не проверился и почему — без адреса и строки таблицы.
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"items[].network", "items[].error", "items[].url"}
    )

    async def run(
        self, settings: WalletCheckSettings, ctx: ExecutionContext
    ) -> BlockResult[WalletCheckOutput]:
        """Check every wallet; an error of a wallet goes to its element.

        Raises:
            FatalError: No address and no rows.
        """
        explorers = Explorers(ctx, settings)
        field = "signers" if settings.check == "multisig" else "blacklisted"

        async def check(
            explorer: ChainExplorer, wallet: Wallet, network: Network, asset: AssetSpec
        ) -> int | bool:
            if settings.check == "multisig":
                return await explorer.multisig_signers(wallet.address)
            return await explorer.usdt_blacklisted(wallet.address)

        items: list[dict[str, Any]] = []
        for wallet in wallets_of(settings):
            item, value = await explorers.for_wallet(wallet, check)
            item.pop("asset", None)
            item[field] = value
            items.append(item)
        errors = sum(1 for item in items if item["error"])
        return BlockResult(WalletCheckOutput(items=items, count=len(items), error_count=errors))
