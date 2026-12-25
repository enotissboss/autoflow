"""Blockchains of the explorer blocks: networks, assets, transfers, transactions.

Shared by the clients of the explorers and the «Крипто» blocks; no I/O here.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum

__all__ = [
    "Network",
    "AssetSpec",
    "ASSETS",
    "Transfer",
    "TxInfo",
    "detect_network",
    "find_asset",
    "address_url",
    "tx_url",
    "USDT_TRC20",
    "USDT_ERC20",
    "USDT_TON",
    "NETWORK_TITLES",
]


class Network(StrEnum):
    """Blockchains of the start version."""

    TRON = "tron"
    ETHEREUM = "ethereum"
    BITCOIN = "bitcoin"
    TON = "ton"


#: dict[Network, str]: Titles of the networks for the user.
NETWORK_TITLES = {
    Network.TRON: "TRON",
    Network.ETHEREUM: "Ethereum",
    Network.BITCOIN: "Bitcoin",
    Network.TON: "TON",
}


@dataclass(frozen=True)
class AssetSpec:
    """Coin or token of a network.

    Attributes:
        network: Network of the asset.
        symbol: Ticker for the user: ``USDT``, ``TRX``.
        contract: Address of the token contract; ``None`` — the coin of the network.
        decimals: Digits after the point of raw amounts (sun, wei, satoshi, token units).
    """

    network: Network
    symbol: str
    contract: str | None
    decimals: int


#: str: Contract of USDT in TRON (tokens are matched by the contract, not by the ticker:
#: TRON has many fake «USDT»).
USDT_TRC20 = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
#: str: Contract of USDT in Ethereum.
USDT_ERC20 = "0xdAC17F958D2ee523a2206206994597C13D831ec7"
#: str: Jetton master of USD₮ in TON (TZ-controls, этап 7).
USDT_TON = "EQCxE6mUtQJKFnGfaROTKOt1lZbDiiX1kCixRv7Nw2Id_sDs"
#: str: Contract of USDC in Ethereum.
USDC_ERC20 = "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48"

#: tuple[AssetSpec, ...]: Assets of the start version.
ASSETS = (
    AssetSpec(Network.TRON, "TRX", None, 6),
    AssetSpec(Network.TRON, "USDT", USDT_TRC20, 6),
    AssetSpec(Network.ETHEREUM, "ETH", None, 18),
    AssetSpec(Network.ETHEREUM, "USDT", USDT_ERC20, 6),
    AssetSpec(Network.ETHEREUM, "USDC", USDC_ERC20, 6),
    AssetSpec(Network.BITCOIN, "BTC", None, 8),
    AssetSpec(Network.TON, "TON", None, 9),
    AssetSpec(Network.TON, "USDT", USDT_TON, 6),
)

#: dict[str, str]: Names of assets users write in sheets → symbol (``USD`` is USDT, as in sheets).
_ALIASES = {
    "USD": "USDT",
    "USDT": "USDT",
    "USDC": "USDC",
    "TRX": "TRX",
    "ETH": "ETH",
    "BTC": "BTC",
    "TON": "TON",
}

_TRON = re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$")
_ETHEREUM = re.compile(r"^0x[0-9a-fA-F]{40}$")
_BITCOIN = re.compile(r"^([13][1-9A-HJ-NP-Za-km-z]{25,34}|bc1[02-9ac-hj-np-z]{11,71})$")
#: re.Pattern: TON: user-friendly (EQ…/UQ…, 48 base64url characters) or raw ``0:<64 hex>``.
_TON = re.compile(r"^([EU]Q[A-Za-z0-9_-]{46}|-?[01]:[0-9a-fA-F]{64})$")


def detect_network(address: str) -> Network | None:
    """Network of an address by its form: ``T…`` TRON, ``0x…`` Ethereum, ``1…/3…/bc1…`` BTC,
    ``EQ…/UQ…/0:…`` TON.
    """
    address = address.strip()
    if _TRON.match(address):
        return Network.TRON
    if _ETHEREUM.match(address):
        return Network.ETHEREUM
    if _BITCOIN.match(address.lower() if address.lower().startswith("bc1") else address):
        return Network.BITCOIN
    if _TON.match(address):
        return Network.TON
    return None


def find_asset(network: Network, name: str) -> AssetSpec | None:
    """Asset of a network by a name: ``USDT``, ``usd``, ``TRX``; ``native``/empty — the coin.

    Returns:
        The asset, or ``None`` if the network has no such asset (``TRX`` in Ethereum).
    """
    key = name.strip().upper()
    if key in ("", "NATIVE"):
        return next(a for a in ASSETS if a.network == network and a.contract is None)
    symbol = _ALIASES.get(key)
    return next((a for a in ASSETS if a.network == network and a.symbol == symbol), None)


def address_url(network: Network, address: str) -> str:
    """Page of an address in the explorer."""
    return {
        Network.TRON: f"https://tronscan.org/#/address/{address}",
        Network.ETHEREUM: f"https://etherscan.io/address/{address}",
        Network.BITCOIN: f"https://www.blockchain.com/explorer/addresses/btc/{address}",
        Network.TON: f"https://tonviewer.com/{address}",
    }[network]


def tx_url(network: Network, tx_hash: str) -> str:
    """Page of a transaction in the explorer."""
    return {
        Network.TRON: f"https://tronscan.org/#/transaction/{tx_hash}",
        Network.ETHEREUM: f"https://etherscan.io/tx/{tx_hash}",
        Network.BITCOIN: f"https://www.blockchain.com/explorer/transactions/btc/{tx_hash}",
        Network.TON: f"https://tonviewer.com/transaction/{tx_hash}",
    }[network]


@dataclass(frozen=True)
class Transfer:
    """Movement of an asset to or from an address.

    Attributes:
        tx_hash: Transaction.
        time: Time of the block (aware).
        from_address: Sender (Bitcoin: the first input of another address).
        to_address: Receiver (Bitcoin: the first output of another address).
        amount: Amount in units of the asset (not raw), always positive.
        incoming: The address received the amount (``False`` — sent it).
        success: The transaction did not fail.
    """

    tx_hash: str
    time: datetime
    from_address: str
    to_address: str
    amount: Decimal
    incoming: bool
    success: bool = True


@dataclass(frozen=True)
class TxInfo:
    """Transaction found by its hash.

    Attributes:
        tx_hash: Transaction.
        success: It did not fail (``None`` — not known yet).
        confirmed: It is in a block (Ethereum, Bitcoin) / confirmed by the network (TRON).
        from_address: Sender.
        to_address: Receiver of the asset (for a token — not the contract).
        amount: Amount of the asset, ``None`` if it moves no asset of the start version.
        asset: Ticker of the asset (``USDT``, ``TRX``…), empty if unknown.
        time: Time of the block, ``None`` while it is not in a block.
    """

    tx_hash: str
    success: bool | None
    confirmed: bool
    from_address: str
    to_address: str
    amount: Decimal | None
    asset: str
    time: datetime | None
