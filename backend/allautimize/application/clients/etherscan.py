"""Etherscan API v2 (Ethereum, ``chainid=1``): balances, transfers, transactions, USDT blacklist.

Only Etherscan, without Alchemy; the key is of the user (credential «Etherscan»).
Etherscan answers 200 also for errors: ``{"status": "0", "result": "<причина>"}``. Rate limits of
the key are kept by the context of a run (``executor/context.py``).
"""

import re
from datetime import datetime
from decimal import Decimal
from typing import Any

from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.clients.explorer_http import ExplorerHttp, from_raw, from_seconds
from allautimize.application.models.app.crypto import (
    ASSETS,
    USDT_ERC20,
    AssetSpec,
    Network,
    Transfer,
    TxInfo,
)
from allautimize.core.settings import settings

__all__ = ["EtherscanClient"]

#: int: Transactions in one page.
PAGE_SIZE = 100
#: str: Selector of ``transfer(address,uint256)`` of ERC-20.
_TRANSFER_SELECTOR = "0xa9059cbb"
#: str: Selector of ``getBlackListStatus(address)`` of the USDT contract.
_BLACKLIST_SELECTOR = "0x59bf1abe"
#: re.Pattern: Errors of the key or of its limit in the body of an answer.
_RATE_LIMIT = re.compile(r"rate limit", re.IGNORECASE)
_BAD_KEY = re.compile(r"invalid api key|missing/invalid api key", re.IGNORECASE)
#: re.Pattern: «No transactions found» and the like: an empty result, not an error.
_EMPTY = re.compile(r"^no (transactions|records) found", re.IGNORECASE)


class EtherscanClient:
    """Etherscan API v2 for Ethereum mainnet."""

    def __init__(self, http: ExplorerHttp) -> None:
        """Init.

        Args:
            http: Requests to Etherscan.
        """
        self._http = http

    async def _call(self, key: str, **params: Any) -> Any:
        """``result`` of a request of the ``account`` module; errors of the body → block errors.

        Raises:
            FatalError: The key is rejected, the request is wrong.
            RetryableError: The limit of the key, Etherscan unavailable.
        """
        data = await self._http.get(
            settings.EXPLORERS.ETHERSCAN_URL,
            params={"chainid": "1", **params, "apikey": key},
        )
        if not isinstance(data, dict):
            raise RetryableError("Etherscan вернул неожиданный ответ")
        result = data.get("result")
        if str(data.get("status")) == "1":
            return result
        message = str(result if isinstance(result, str) else data.get("message", ""))
        if isinstance(result, list) or _EMPTY.match(str(data.get("message", ""))):
            return []
        if _RATE_LIMIT.search(message):
            raise RetryableError("Etherscan: превышен лимит запросов ключа", 1.0)
        if _BAD_KEY.search(message):
            raise FatalError("Etherscan не принял ключ API: проверьте подключение")
        raise FatalError(f"Etherscan отклонил запрос: {message[:200]}")

    async def _proxy(self, key: str, action: str, **params: Any) -> Any:
        """``result`` of a JSON-RPC call of the ``proxy`` module (``None`` — not found).

        Raises:
            FatalError: The key is rejected.
            RetryableError: The limit of the key, Etherscan unavailable.
        """
        data = await self._http.get(
            settings.EXPLORERS.ETHERSCAN_URL,
            params={"chainid": "1", "module": "proxy", "action": action, **params, "apikey": key},
        )
        if not isinstance(data, dict):
            raise RetryableError("Etherscan вернул неожиданный ответ")
        if "jsonrpc" in data and "error" not in data:
            return data.get("result")
        message = str(data.get("result") or (data.get("error") or {}).get("message", ""))
        if _RATE_LIMIT.search(message):
            raise RetryableError("Etherscan: превышен лимит запросов ключа", 1.0)
        if _BAD_KEY.search(message):
            raise FatalError("Etherscan не принял ключ API: проверьте подключение")
        raise FatalError(f"Etherscan отклонил запрос: {message[:200]}")

    async def balance(self, key: str, address: str, asset: AssetSpec) -> Decimal:
        """Balance of ETH or an ERC-20 token in units of the asset.

        Raises:
            FatalError: The key is rejected or the address is wrong.
            RetryableError: The limit of the key, Etherscan unavailable.
        """
        if asset.contract is None:
            raw = await self._call(
                key, module="account", action="balance", address=address, tag="latest"
            )
        else:
            raw = await self._call(
                key,
                module="account",
                action="tokenbalance",
                contractaddress=asset.contract,
                address=address,
                tag="latest",
            )
        if not isinstance(raw, str) or not raw.isdigit():
            raise RetryableError("Etherscan вернул неожиданный баланс")
        return from_raw(raw, asset.decimals)

    async def transfers(
        self, key: str, address: str, asset: AssetSpec, since: datetime
    ) -> list[Transfer]:
        """Transfers of the asset to and from the address since a moment, newest first.

        ETH — transactions with a value (``txlist``); tokens — ``tokentx`` of the contract.

        Raises:
            FatalError: The key is rejected; too many transfers for the period.
            RetryableError: The limit of the key, Etherscan unavailable.
        """
        params: dict[str, Any] = {"module": "account", "address": address, "sort": "desc"}
        if asset.contract is None:
            params["action"] = "txlist"
        else:
            params.update(action="tokentx", contractaddress=asset.contract)
        result: list[Transfer] = []
        own = address.lower()
        for page in range(1, settings.EXPLORERS.MAX_PAGES + 1):
            batch = await self._call(key, **params, page=str(page), offset=str(PAGE_SIZE))
            if not isinstance(batch, list):
                raise RetryableError("Etherscan вернул неожиданный ответ о переводах")
            for item in batch:
                moment = from_seconds(item["timeStamp"])
                if moment < since:
                    return result  # sort=desc: the rest are older
                decimals = int(item.get("tokenDecimal") or asset.decimals)
                amount = from_raw(item.get("value", "0"), decimals)
                if amount == 0:
                    continue  # a call of a contract without ETH
                result.append(
                    Transfer(
                        tx_hash=str(item["hash"]),
                        time=moment,
                        from_address=str(item.get("from", "")),
                        to_address=str(item.get("to", "")),
                        amount=amount,
                        incoming=str(item.get("to", "")).lower() == own,
                        success=str(item.get("isError", "0")) == "0",
                    )
                )
            if len(batch) < PAGE_SIZE:
                return result
        raise FatalError("Слишком много переводов за период: сократите период проверки")

    async def transaction(self, key: str, tx_hash: str) -> TxInfo | None:
        """Transaction by hash: ETH or a ``transfer`` of a known token; ``None`` — not found.

        Raises:
            FatalError: The key is rejected.
            RetryableError: The limit of the key, Etherscan unavailable.
        """
        tx = await self._proxy(key, "eth_getTransactionByHash", txhash=tx_hash)
        if not isinstance(tx, dict):
            return None
        receipt = await self._proxy(key, "eth_getTransactionReceipt", txhash=tx_hash)
        confirmed = isinstance(receipt, dict) and receipt.get("blockNumber") is not None
        success = (receipt.get("status") == "0x1") if isinstance(receipt, dict) else None
        moment = None
        if tx.get("blockNumber"):
            block = await self._proxy(
                key, "eth_getBlockByNumber", tag=tx["blockNumber"], boolean="false"
            )
            if isinstance(block, dict) and block.get("timestamp"):
                moment = from_seconds(block["timestamp"])
        to, asset = str(tx.get("to") or ""), "ETH"
        amount: Decimal | None = from_raw(tx.get("value", "0x0"), 18)
        data = str(tx.get("input") or "")
        if data.startswith(_TRANSFER_SELECTOR) and len(data) >= 138:
            token = _token(to)
            to = "0x" + data[34:74]
            amount, asset = (
                (from_raw("0x" + data[74:138], token.decimals), token.symbol)
                if token
                else (None, "")
            )
        return TxInfo(
            tx_hash=tx_hash,
            success=success,
            confirmed=confirmed,
            from_address=str(tx.get("from", "")),
            to_address=to,
            amount=amount,
            asset=asset,
            time=moment,
        )

    async def multisig_signers(self, key: str, address: str) -> int:
        """Multisig is checked only for TRON.

        Raises:
            FatalError: Always.
        """
        raise FatalError("Проверка мультисига есть только для TRON")

    async def usdt_blacklisted(self, key: str, address: str) -> bool:
        """Whether USDT of the address are frozen: ``getBlackListStatus(address)`` of the contract.

        Raises:
            FatalError: The key is rejected.
            RetryableError: The limit of the key, Etherscan unavailable, an unexpected answer.
        """
        call = _BLACKLIST_SELECTOR + address.lower().removeprefix("0x").rjust(64, "0")
        result = await self._proxy(key, "eth_call", to=USDT_ERC20, data=call, tag="latest")
        if not isinstance(result, str) or not result.startswith("0x"):
            raise RetryableError("Etherscan вернул неожиданный ответ о блокировке USDT")
        return int(result, 16) == 1


def _token(contract: str) -> AssetSpec | None:
    """Known token of Ethereum by its contract."""
    return next(
        (
            asset
            for asset in ASSETS
            if asset.network == Network.ETHEREUM
            and asset.contract is not None
            and asset.contract.lower() == contract.lower()
        ),
        None,
    )
