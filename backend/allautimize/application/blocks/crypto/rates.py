"""Action ``crypto.rate`` («Курс криптовалюты»): rates of coins, CoinGecko (TZ-controls, этап 7).

The public API of CoinGecko, without a key: one request for all coins of the node, at most one
request a second from the whole service (``rate`` of ``ctx.http``). Also used by «Баланс
кошелька» for the balance in USD.
"""

import json
import re
from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    RetryableError,
    choice_field,
    template_field,
)
from allautimize.core.settings import settings

__all__ = [
    "CryptoRate",
    "CryptoRateSettings",
    "CryptoRateOutput",
    "COIN_IDS",
    "rates_of",
    "coins_of",
]

#: dict[str, str]: Tickers → ids of CoinGecko; another word is taken as an id («solana»).
COIN_IDS = {
    "BTC": "bitcoin",
    "ETH": "ethereum",
    "TRX": "tron",
    "TON": "the-open-network",
    "USDT": "tether",
    "USD": "tether",
    "USDC": "usd-coin",
}
#: dict[str, str]: Currencies of the rates → titles.
CURRENCIES = {"usd": "USD", "eur": "EUR", "rub": "RUB"}
#: int: Most coins of one node.
MAX_COINS = 30
#: re.Pattern: An id of CoinGecko: lower letters, digits, dashes.
_COIN_ID = re.compile(r"^[a-z0-9-]{1,60}$")


async def rates_of(ctx: ExecutionContext, coins: list[str], currency: str) -> dict[str, float]:
    """Rates of coins (tickers or CoinGecko ids) in a currency; a coin without a rate is left out.

    Raises:
        FatalError: A coin is not a ticker nor an id.
        RetryableError: CoinGecko is unavailable or limits the requests.
    """
    ids: dict[str, str] = {}
    for coin in coins:
        key = coin.strip().upper()
        coin_id = COIN_IDS.get(key, coin.strip().lower())
        if not _COIN_ID.match(coin_id):
            raise FatalError(f"«{coin[:30]}» — не тикер и не id монеты CoinGecko")
        ids[key] = coin_id
    if not ids:
        return {}
    http = await ctx.http()
    reply = await http.request(
        "GET",
        f"{settings.EXPLORERS.COINGECKO_URL.rstrip('/')}/simple/price",
        params=[("ids", ",".join(sorted(set(ids.values())))), ("vs_currencies", currency)],
        timeout=10.0,
        rate=("coingecko", 1),
    )
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("CoinGecko ограничивает частоту запросов или недоступен", 30)
    try:
        data: Any = json.loads(reply.text) if reply.status == 200 else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        raise RetryableError(f"CoinGecko вернул неожиданный ответ ({reply.status})")
    found: dict[str, float] = {}
    for key, coin_id in ids.items():
        price = (data.get(coin_id) or {}).get(currency)
        if isinstance(price, (int, float)):
            found[key] = float(price)
    return found


def coins_of(text: str) -> list[str]:
    """Coins of a text: «BTC, ETH TON» → ``["BTC", "ETH", "TON"]`` (no repeats)."""
    seen: dict[str, None] = {}
    for word in re.split(r"[\s,;]+", text):
        if word.strip():
            seen.setdefault(word.strip(), None)
    return list(seen)


class CryptoRateSettings(BlockSettings):
    """Settings of ``crypto.rate``."""

    coins: str = template_field(
        "Монеты",
        default="BTC",
        examples=["BTC, ETH, TON, TRX", "{{ n1.items.0.asset }}"],
        description="Тикеры через запятую (BTC, ETH, TRX, TON, USDT, USDC) или id CoinGecko",
    )
    currency: str = choice_field("Валюта курса", CURRENCIES, "usd")


class CoinRate(BlockOutput):
    """Rate of one coin."""

    coin: str = Field(title="Монета")
    price: float = Field(title="Курс")


class CryptoRateOutput(BlockOutput):
    """Output of ``crypto.rate``."""

    rates: dict[str, float] = Field(
        title="Курсы по тикерам", description="{{ nX.rates.BTC }}; тикеры — большими буквами"
    )
    items: list[CoinRate] = Field(title="Курсы списком")
    rate: float | None = Field(default=None, title="Курс (если монета одна)")
    missing: list[str] = Field(default_factory=list, title="Монеты без курса")


class CryptoRate(Block[CryptoRateSettings, CryptoRateOutput]):
    """Rates of coins to USD (EUR, RUB) from CoinGecko."""

    type: ClassVar[str] = "crypto.rate"
    version: ClassVar[int] = 1
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Курс криптовалюты"
    description: ClassVar[str] = (
        "Курс монет к USD, EUR или RUB по CoinGecko: BTC, ETH, TRX, TON, USDT, USDC и другие."
    )
    timeout: ClassVar[float] = 40.0
    Settings = CryptoRateSettings
    Output = CryptoRateOutput
    # Курсы — публичные данные, не данные пользователя.
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"items[].coin", "items[].price", "missing"}
    )

    async def run(
        self, settings: CryptoRateSettings, ctx: ExecutionContext
    ) -> BlockResult[CryptoRateOutput]:
        """Ask CoinGecko once for all coins.

        Raises:
            FatalError: No coins, too many, a wrong one, or none has a rate.
            RetryableError: CoinGecko is unavailable.
        """
        coins = coins_of(settings.coins)
        if not coins:
            raise FatalError("Укажите монеты: BTC, ETH, TON…")
        if len(coins) > MAX_COINS:
            raise FatalError(f"Слишком много монет: {len(coins)} > {MAX_COINS}")
        found = await rates_of(ctx, coins, settings.currency)
        keys = [coin.upper() for coin in coins]
        missing = [coin for coin, key in zip(coins, keys) if key not in found]
        if not found:
            raise FatalError(f"CoinGecko не знает курса: {', '.join(missing)}")
        items = [CoinRate(coin=key, price=found[key]) for key in keys if key in found]
        return BlockResult(
            CryptoRateOutput(
                rates=found,
                items=items,
                rate=items[0].price if len(coins) == 1 else None,
                missing=missing,
            )
        )
