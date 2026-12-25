"""Bitcoin: blockchain.info, and mempool.space when blockchain.info refuses (no keys for both).

Only confirmed transactions count as transfers: the time of an unconfirmed one is the time it
was seen, and its amount may still change.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any

from allautimize.application.blocks.base import BlockError, FatalError, RetryableError
from allautimize.application.clients.explorer_http import ExplorerHttp, from_raw, from_seconds
from allautimize.application.models.app.crypto import AssetSpec, Transfer, TxInfo
from allautimize.core.settings import settings

__all__ = ["BlockchainInfoClient"]

#: int: Digits of satoshi.
_BTC_DECIMALS = 8
#: int: Transactions of an address read at once (blockchain.info ``rawaddr``).
_TXS_LIMIT = 50


class BlockchainInfoClient:
    """Balances, transfers and transactions of Bitcoin addresses."""

    def __init__(self, blockchain: ExplorerHttp, mempool: ExplorerHttp) -> None:
        """Init.

        Args:
            blockchain: Requests to blockchain.info.
            mempool: Requests to mempool.space (the reserve).
        """
        self._blockchain = blockchain
        self._mempool = mempool

    @staticmethod
    def _bc(path: str) -> str:
        return f"{settings.EXPLORERS.BLOCKCHAIN_INFO_URL.rstrip('/')}/{path}"

    @staticmethod
    def _mp(path: str) -> str:
        return f"{settings.EXPLORERS.MEMPOOL_URL.rstrip('/')}/{path}"

    async def balance(self, key: str, address: str, asset: AssetSpec) -> Decimal:
        """Final balance of the address in BTC (with unconfirmed, as blockchain.info shows it).

        Raises:
            RetryableError: Both explorers are unavailable.
        """
        try:
            data = await self._blockchain.get(self._bc("balance"), params={"active": address})
            final = (data or {}).get(address, {}).get("final_balance")
            if isinstance(final, int) and final >= 0:
                return from_raw(final, _BTC_DECIMALS)
        except BlockError:
            pass  # the reserve below
        data = await self._mempool.get(self._mp(f"address/{address}"))
        try:
            chain, pool = data["chain_stats"], data.get("mempool_stats") or {}
            sats = (
                int(chain["funded_txo_sum"])
                - int(chain["spent_txo_sum"])
                + int(pool.get("funded_txo_sum", 0))
                - int(pool.get("spent_txo_sum", 0))
            )
        except (KeyError, TypeError, ValueError) as error:
            raise RetryableError("Не удалось получить баланс BTC") from error
        return from_raw(sats, _BTC_DECIMALS)

    async def transfers(
        self, key: str, address: str, asset: AssetSpec, since: datetime
    ) -> list[Transfer]:
        """Confirmed transactions of the address since a moment, newest first.

        The amount is the change of the balance of the address in the transaction.

        Raises:
            FatalError: More than :data:`_TXS_LIMIT` transactions in the period.
            RetryableError: Both explorers are unavailable.
        """
        txs: Any = None
        try:
            data = await self._blockchain.get(
                self._bc(f"rawaddr/{address}"), params={"limit": _TXS_LIMIT}
            )
            txs = data.get("txs") if isinstance(data, dict) else None
        except BlockError:
            pass  # the reserve below
        if isinstance(txs, list):
            return self._limit([_from_blockchain(tx, address) for tx in txs], since, len(txs))
        txs = await self._mempool.get(self._mp(f"address/{address}/txs"))
        if not isinstance(txs, list):
            raise RetryableError("Не удалось получить транзакции BTC")
        return self._limit([_from_mempool(tx, address) for tx in txs], since, len(txs), 25)

    @staticmethod
    def _limit(
        found: list[Transfer | None], since: datetime, read: int, page: int = _TXS_LIMIT
    ) -> list[Transfer]:
        """Transfers since the moment; the page is full and all of it is newer — data are lost."""
        transfers = [t for t in found if t is not None]
        fresh = [t for t in transfers if t.time >= since]
        if read >= page and len(fresh) == len(transfers):
            raise FatalError("Слишком много транзакций BTC за период: сократите период проверки")
        return sorted(fresh, key=lambda t: t.time, reverse=True)

    async def transaction(self, key: str, tx_hash: str) -> TxInfo | None:
        """Transaction by hash: the first input and the first output; ``None`` — not found.

        Raises:
            RetryableError: blockchain.info is unavailable.
        """
        tx = await self._blockchain.get(self._bc(f"rawtx/{tx_hash}"))
        if not isinstance(tx, dict) or not tx.get("hash"):
            return None
        inputs = [i.get("prev_out") or {} for i in tx.get("inputs") or []]
        outputs = tx.get("out") or []
        first_out = outputs[0] if outputs else {}
        return TxInfo(
            tx_hash=tx_hash,
            success=True,
            confirmed=tx.get("block_height") is not None,
            from_address=str(inputs[0].get("addr", "")) if inputs else "",
            to_address=str(first_out.get("addr", "")),
            amount=from_raw(first_out.get("value", 0), _BTC_DECIMALS),
            asset="BTC",
            time=from_seconds(tx["time"]) if tx.get("time") else None,
        )

    async def multisig_signers(self, key: str, address: str) -> int:
        """Multisig is checked only for TRON.

        Raises:
            FatalError: Always.
        """
        raise FatalError("Проверка мультисига есть только для TRON")

    async def usdt_blacklisted(self, key: str, address: str) -> bool:
        """Bitcoin has no USDT.

        Raises:
            FatalError: Always.
        """
        raise FatalError("Блокировка USDT проверяется только для TRON и Ethereum")


def _counterpart(addresses: list[str], own: str) -> str:
    """First address of the list that is not the own one."""
    return next((a for a in addresses if a and a != own), "")


def _transfer(
    tx_hash: str, moment: datetime, own: str, net: int, senders: list[str], receivers: list[str]
) -> Transfer | None:
    """Transfer of the address by the change of its balance; ``None`` — the change is zero."""
    if net == 0:
        return None
    incoming = net > 0
    return Transfer(
        tx_hash=tx_hash,
        time=moment,
        from_address=_counterpart(senders, own) if incoming else own,
        to_address=own if incoming else _counterpart(receivers, own),
        amount=from_raw(abs(net), _BTC_DECIMALS),
        incoming=incoming,
    )


def _from_blockchain(tx: dict[str, Any], own: str) -> Transfer | None:
    """Transfer of a transaction of blockchain.info ``rawaddr`` (``result`` — the change)."""
    if tx.get("block_height") is None:
        return None  # unconfirmed
    senders = [str((i.get("prev_out") or {}).get("addr", "")) for i in tx.get("inputs") or []]
    receivers = [str(o.get("addr", "")) for o in tx.get("out") or []]
    return _transfer(
        str(tx["hash"]), from_seconds(tx["time"]), own, int(tx.get("result", 0)), senders, receivers
    )


def _from_mempool(tx: dict[str, Any], own: str) -> Transfer | None:
    """Transfer of a transaction of mempool.space (Esplora): outputs to the address − its inputs."""
    status = tx.get("status") or {}
    if not status.get("confirmed"):
        return None
    vin = [i.get("prevout") or {} for i in tx.get("vin") or []]
    vout = tx.get("vout") or []
    net = sum(int(o.get("value", 0)) for o in vout if o.get("scriptpubkey_address") == own) - sum(
        int(i.get("value", 0)) for i in vin if i.get("scriptpubkey_address") == own
    )
    return _transfer(
        str(tx["txid"]),
        from_seconds(status["block_time"]),
        own,
        net,
        [str(i.get("scriptpubkey_address", "")) for i in vin],
        [str(o.get("scriptpubkey_address", "")) for o in vout],
    )
