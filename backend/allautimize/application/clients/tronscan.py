"""Tronscan (TRON): balances, transfers, transactions, multisig; USDT blacklist via TronGrid.

The key is of the user (credential «Tronscan»): header ``TRON-PRO-API-KEY``. Tokens are
matched by the contract, not by the ticker: TRON has many fake «USDT». Rate limits of the key
are kept by the context of a run (``executor/context.py``), not here.
"""

import hashlib
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.clients.explorer_http import ExplorerHttp, from_ms, from_raw
from allautimize.application.models.app.crypto import USDT_TRC20, AssetSpec, Transfer, TxInfo
from allautimize.core.settings import settings

__all__ = ["TronscanClient", "tron_abi_address"]

#: str: Alphabet of base58 addresses.
_B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
#: int: Transfers in one page of Tronscan.
PAGE_SIZE = 50
#: str: ``token_id`` of TRX in the wallet of Tronscan.
_TRX_TOKEN_ID = "_"


def tron_abi_address(address: str) -> str:
    """Base58Check address of TRON → ABI parameter ``address`` (32 bytes hex, without ``41``).

    Raises:
        FatalError: Not an address of TRON.
    """
    number = 0
    for char in address:
        index = _B58.find(char)
        if index < 0:
            raise FatalError(f"Неверный адрес TRON: {address}")
        number = number * 58 + index
    try:
        raw = number.to_bytes(25, "big")
    except OverflowError as error:
        raise FatalError(f"Неверный адрес TRON: {address}") from error
    payload, checksum = raw[:21], raw[21:]
    digest = hashlib.sha256(hashlib.sha256(payload).digest()).digest()
    if payload[0] != 0x41 or digest[:4] != checksum:
        raise FatalError(f"Неверный адрес TRON: {address}")
    return payload[1:].hex().rjust(64, "0")


class TronscanClient:
    """Tronscan API and the view call of TronGrid."""

    def __init__(self, http: ExplorerHttp, trongrid: ExplorerHttp) -> None:
        """Init.

        Args:
            http: Requests to Tronscan.
            trongrid: Requests to TronGrid (no key: one call — the USDT blacklist).
        """
        self._http = http
        self._trongrid = trongrid

    @staticmethod
    def _url(path: str) -> str:
        return f"{settings.EXPLORERS.TRONSCAN_URL.rstrip('/')}/{path}"

    @staticmethod
    def _headers(key: str) -> dict[str, str]:
        """Header of the key; without a key Tronscan answers only some requests."""
        return {"TRON-PRO-API-KEY": key} if key else {}

    async def balance(self, key: str, address: str, asset: AssetSpec) -> Decimal:
        """Balance of TRX or a TRC-20 token in units of the asset (no token — 0).

        Raises:
            FatalError: The key is rejected.
            RetryableError: Tronscan is unavailable or the answer is unexpected.
        """
        data = await self._http.get(
            self._url("account/wallet"), params={"address": address}, headers=self._headers(key)
        )
        tokens = data.get("data") if isinstance(data, dict) else None
        if not isinstance(tokens, list):
            raise RetryableError("Tronscan вернул неожиданный ответ о балансе")
        wanted = asset.contract or _TRX_TOKEN_ID
        balance = Decimal(0)
        for token in tokens:
            if not isinstance(token, dict):
                continue
            is_trx = asset.contract is None and str(token.get("token_abbr", "")).lower() == "trx"
            if token.get("token_id") != wanted and not is_trx:
                continue
            try:
                balance += Decimal(str(token.get("balance", "0")))
            except InvalidOperation as error:
                raise RetryableError("Tronscan вернул неожиданный баланс") from error
        return balance

    async def transfers(
        self, key: str, address: str, asset: AssetSpec, since: datetime
    ) -> list[Transfer]:
        """Transfers of the asset to and from the address since a moment, newest first.

        Raises:
            FatalError: The key is rejected; too many transfers for the period.
            RetryableError: Tronscan is unavailable or the answer is unexpected.
        """
        if asset.contract is None:
            return await self._trx_transfers(key, address, since)
        return await self._token_transfers(key, address, asset, since)

    async def _token_transfers(
        self, key: str, address: str, asset: AssetSpec, since: datetime
    ) -> list[Transfer]:
        result: list[Transfer] = []
        now_ms = int(datetime.now(UTC).timestamp() * 1000)
        for page in range(settings.EXPLORERS.MAX_PAGES):
            data = await self._http.get(
                self._url("token_trc20/transfers"),
                params={
                    "relatedAddress": address,
                    "contract_address": asset.contract,
                    "start_timestamp": int(since.timestamp() * 1000),
                    "end_timestamp": now_ms,
                    "limit": PAGE_SIZE,
                    "start": page * PAGE_SIZE,
                },
                headers=self._headers(key),
            )
            batch = data.get("token_transfers") if isinstance(data, dict) else None
            if not isinstance(batch, list):
                raise RetryableError("Tronscan вернул неожиданный ответ о переводах")
            for item in batch:
                decimals = int((item.get("tokenInfo") or {}).get("tokenDecimal", asset.decimals))
                result.append(
                    Transfer(
                        tx_hash=str(item["transaction_id"]),
                        time=from_ms(item["block_ts"]),
                        from_address=str(item.get("from_address", "")),
                        to_address=str(item.get("to_address", "")),
                        amount=from_raw(item.get("quant", "0"), decimals),
                        incoming=item.get("to_address") == address,
                        success=item.get("finalResult", item.get("contractRet")) == "SUCCESS"
                        and not item.get("revert"),
                    )
                )
            if len(batch) < PAGE_SIZE:
                return result
        raise FatalError("Слишком много переводов за период: сократите период проверки")

    async def _trx_transfers(self, key: str, address: str, since: datetime) -> list[Transfer]:
        result: list[Transfer] = []
        for page in range(settings.EXPLORERS.MAX_PAGES):
            data = await self._http.get(
                self._url("transfer/trx"),
                params={
                    "address": address,
                    "start": page * PAGE_SIZE,
                    "limit": PAGE_SIZE,
                    "direction": 0,
                    "reverse": "true",
                },
                headers=self._headers(key),
            )
            batch = data.get("data") if isinstance(data, dict) else None
            if not isinstance(batch, list):
                raise RetryableError("Tronscan вернул неожиданный ответ о переводах TRX")
            for item in batch:
                moment = from_ms(item["block_timestamp"])
                if moment < since:
                    return result  # newest first: the rest are older
                result.append(
                    Transfer(
                        tx_hash=str(item["hash"]),
                        time=moment,
                        from_address=str(item.get("from", "")),
                        to_address=str(item.get("to", "")),
                        amount=from_raw(item.get("amount", "0"), int(item.get("decimals", 6))),
                        incoming=item.get("to") == address,
                        success=item.get("contract_ret") == "SUCCESS" and not item.get("revert"),
                    )
                )
            if len(batch) < PAGE_SIZE:
                return result
        raise FatalError("Слишком много переводов за период: сократите период проверки")

    async def transaction(self, key: str, tx_hash: str) -> TxInfo | None:
        """Transaction by hash: TRX or a TRC-20 transfer; ``None`` — no such transaction.

        Raises:
            FatalError: The key is rejected.
            RetryableError: Tronscan is unavailable.
        """
        data = await self._http.get(
            self._url("transaction-info"), params={"hash": tx_hash}, headers=self._headers(key)
        )
        if not isinstance(data, dict) or not data.get("hash"):
            return None
        success = data.get("contractRet") == "SUCCESS" and not data.get("revert")
        moment = from_ms(data["timestamp"]) if data.get("timestamp") else None
        tokens: list[dict[str, Any]] = data.get("trc20TransferInfo") or []
        if tokens:
            token = tokens[0]
            known = token.get("contract_address") == USDT_TRC20
            return TxInfo(
                tx_hash=tx_hash,
                success=success,
                confirmed=bool(data.get("confirmed")),
                from_address=str(token.get("from_address", "")),
                to_address=str(token.get("to_address", "")),
                amount=from_raw(token.get("amount_str", "0"), int(token.get("decimals", 6))),
                asset="USDT" if known else str(token.get("symbol", "")),
                time=moment,
            )
        contract = data.get("contractData") or {}
        is_trx = data.get("contractType") == 1
        return TxInfo(
            tx_hash=tx_hash,
            success=success,
            confirmed=bool(data.get("confirmed")),
            from_address=str(data.get("ownerAddress", "")),
            to_address=str(contract.get("to_address", data.get("toAddress", ""))),
            amount=from_raw(contract.get("amount", "0"), 6) if is_trx else None,
            asset="TRX" if is_trx else "",
            time=moment,
        )

    async def multisig_signers(self, key: str, address: str) -> int:
        """Keys of the Owner Permission (the real multisig of a wallet; Active stays one key).

        Raises:
            FatalError: The key is rejected.
            RetryableError: Tronscan is unavailable or has no permission data.
        """
        data = await self._http.get(
            self._url("accountv2"), params={"address": address}, headers=self._headers(key)
        )
        permission: Any = None
        if isinstance(data, dict):
            permission = data.get("ownerPermission", data.get("owner_permission"))
        if isinstance(permission, list):
            permission = permission[0] if permission else None
        keys = permission.get("keys") if isinstance(permission, dict) else None
        if not isinstance(keys, list):
            raise RetryableError("Tronscan не вернул права кошелька (Owner Permission)")
        return len(keys)

    async def usdt_blacklisted(self, key: str, address: str) -> bool:
        """Whether USDT of the address are frozen: ``isBlackListed(address)`` of the contract.

        Raises:
            FatalError: Not an address of TRON.
            RetryableError: TronGrid is unavailable or the answer is unexpected.
        """
        data = await self._trongrid.post(
            f"{settings.EXPLORERS.TRONGRID_URL.rstrip('/')}/wallet/triggerconstantcontract",
            json={
                "owner_address": address,
                "contract_address": USDT_TRC20,
                "function_selector": "isBlackListed(address)",
                "parameter": tron_abi_address(address),
                "visible": True,
            },
        )
        result = data.get("result") if isinstance(data, dict) else None
        constant = data.get("constant_result") if isinstance(data, dict) else None
        if (
            not isinstance(result, dict)
            or result.get("result") is not True
            or not isinstance(constant, list)
            or not constant
        ):
            raise RetryableError("TronGrid вернул неожиданный ответ о блокировке USDT")
        return int(str(constant[0]) or "0", 16) == 1
