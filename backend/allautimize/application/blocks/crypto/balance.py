"""Action ``crypto.balance``: balances of wallets of TRON, Ethereum, Bitcoin and TON.

A wallet is one address or a row of a sheet; each element keeps its row, so «Фильтр списка»
compares the balance with the limit of the same row: ``balance`` < ``row.Лимит``.
«Все активы сети» and «Посчитать в USD» (TZ-controls, этап 7): every known asset of the network
of a wallet and the sum by the rates of CoinGecko.
"""

from decimal import Decimal
from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockError,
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
from allautimize.application.blocks.crypto.rates import rates_of
from allautimize.application.models.app.crypto import ASSETS, AssetSpec, Network, detect_network

__all__ = ["WalletBalance", "WalletBalanceSettings", "WalletBalanceOutput"]


class WalletBalanceSettings(WalletsSettings):
    """Settings of ``crypto.balance``."""

    # Optional, so the version stays 1 (TZ-controls, этап 7).
    all_assets: bool = Field(
        default=False,
        title="Все активы сети",
        description="Монета сети и её токены (USDT, USDC) — в balances; «Актив» не нужен",
    )
    in_usd: bool = Field(
        default=False,
        title="Посчитать в USD",
        description="По курсу CoinGecko: usd у кошелька и usd_total по всем",
    )


class WalletBalanceOutput(BlockOutput):
    """Output of ``crypto.balance``."""

    items: list[dict[str, Any]] = Field(
        title="Кошельки",
        description=(
            "address, network, asset, balance, url, error, row; balances (все активы), usd — "
            "{{ nX.items.0.balance }}, в «Фильтре списка» поле balance"
        ),
    )
    balance: float | None = Field(default=None, title="Баланс (если кошелёк один)")
    count: int = Field(title="Сколько кошельков")
    error_count: int = Field(title="Сколько не удалось проверить")
    usd_total: float | None = Field(default=None, title="Всего в USD (если «в USD»)")
    usd_error: str = Field(default="", title="Почему нет курса в USD")


class WalletBalance(Block[WalletBalanceSettings, WalletBalanceOutput]):
    """Balances of wallets: USDT, USDC, the coin of the network or all of them."""

    type: ClassVar[str] = "crypto.balance"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"asset_field", "all_assets", "in_usd"})
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Баланс кошелька"
    description: ClassVar[str] = (
        "Баланс одного кошелька или списка из таблицы: TRON (Tronscan), Ethereum (Etherscan), "
        "Bitcoin, TON (TonAPI). Сеть определяется по адресу; все активы сети, сумма в USD."
    )
    timeout: ClassVar[float] = 600.0
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=1)
    Settings = WalletBalanceSettings
    Output = WalletBalanceOutput
    # Какой кошелёк не проверился и почему — без адреса и строки таблицы.
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "items[].network",
            "items[].asset",
            "items[].error",
            "items[].url",
            "items[].balances[].asset",
            "items[].balances[].error",
            "usd_error",
        }
    )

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
            if settings.all_assets:
                items.append(await self._all_assets(explorers, wallet))
                continue
            item, value = await explorers.for_wallet(wallet, self._balance)
            item["balance"] = float(value) if value is not None else None
            items.append(item)
        usd_total: float | None = None
        usd_error = ""
        if settings.in_usd:
            usd_total, usd_error = await self._in_usd(ctx, items)
        errors = sum(1 for item in items if item["error"])
        first = items[0]["balance"] if len(items) == 1 else None
        return BlockResult(
            WalletBalanceOutput(
                items=items,
                balance=first,
                count=len(items),
                error_count=errors,
                usd_total=usd_total,
                usd_error=usd_error,
            )
        )

    async def _all_assets(self, explorers: Explorers, wallet: Wallet) -> dict[str, Any]:
        """Every known asset of the network of the wallet: ``balances`` of the element.

        The element has an error only when no asset could be checked.
        """
        network = detect_network(wallet.address)
        assets = [a for a in ASSETS if a.network == network]
        if not assets:  # an unknown address: the error of the element, as usual
            item, _ = await explorers.for_wallet(
                Wallet(wallet.address, "native", wallet.row), self._balance
            )
            item.update(balance=None, balances=[])
            return item
        item = {}
        balances: list[dict[str, Any]] = []
        for asset in assets:
            one, value = await explorers.for_wallet(
                Wallet(wallet.address, asset.symbol, wallet.row), self._balance
            )
            item = item or one
            balances.append(
                {
                    "asset": asset.symbol,
                    "balance": float(value) if value is not None else None,
                    "error": one["error"],
                }
            )
        failed = [b["error"] for b in balances if b["error"]]
        item.update(
            asset=", ".join(a.symbol for a in assets),
            balance=None,
            balances=balances,
            error="; ".join(dict.fromkeys(failed)) if len(failed) == len(balances) else "",
        )
        return item

    @staticmethod
    async def _in_usd(
        ctx: ExecutionContext, items: list[dict[str, Any]]
    ) -> tuple[float | None, str]:
        """``usd`` of every element and the total; without rates — why (the balances stay)."""
        parts: list[tuple[dict[str, Any], dict[str, Any]]] = []  # (element, asset + balance)
        for item in items:
            item["usd"] = None
            for part in item.get("balances") or [item]:
                parts.append((item, part))
        symbols = sorted({str(p["asset"]) for _, p in parts if p.get("balance") is not None})
        try:
            rates = await rates_of(ctx, symbols, "usd") if symbols else {}
        except BlockError as error:
            return None, f"Нет курсов CoinGecko: {error.message}"
        total = 0.0
        for item, part in parts:
            rate = rates.get(str(part["asset"]).upper())
            if part.get("balance") is None or rate is None:
                continue
            usd = round(float(part["balance"]) * rate, 2)
            if part is not item:
                part["usd"] = usd
            item["usd"] = round((item["usd"] or 0.0) + usd, 2)
            total += usd
        missing = [s for s in symbols if s.upper() not in rates]
        return round(total, 2), (f"Нет курса: {', '.join(missing)}" if missing else "")
