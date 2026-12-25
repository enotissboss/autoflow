"""TonAPI (TON): balances of TON and jettons, transfers, transactions (TZ-controls, этап 7).

The key is of the user (credential «TonAPI», header ``Authorization: Bearer``); without a key
TonAPI answers at its public limit — the context keeps one slot a second for the whole service.
Addresses are compared in the raw form ``0:<hex>``: TonAPI answers raw, users type ``EQ…/UQ…``.
Jettons are matched by the master address, not by the ticker.
"""

import base64
from datetime import datetime
from decimal import Decimal
from typing import Any

from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.clients.explorer_http import ExplorerHttp, from_raw, from_seconds
from allautimize.application.models.app.crypto import AssetSpec, Transfer, TxInfo
from allautimize.core.settings import settings

__all__ = ["TonApiClient", "ton_raw", "ton_friendly"]

#: int: Events in one page of TonAPI.
PAGE_SIZE = 100
#: int: Tag of a non-bounceable user-friendly address (``UQ…``), how wallets show it.
_NON_BOUNCEABLE = 0x51
_BOUNCEABLE = 0x11


def _crc16(data: bytes) -> int:
    """CRC-16/XMODEM of a user-friendly address."""
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else crc << 1
            crc &= 0xFFFF
    return crc


def ton_raw(address: str) -> str:
    """Raw form ``<workchain>:<hex>`` of a TON address (``EQ…``, ``UQ…`` or raw).

    Raises:
        FatalError: Not a TON address (wrong length or checksum).
    """
    address = address.strip()
    if ":" in address:
        workchain, _, hex_part = address.partition(":")
        if len(hex_part) != 64:
            raise FatalError(f"Неверный адрес TON: {address}")
        try:
            return f"{int(workchain)}:{bytes.fromhex(hex_part).hex()}"
        except ValueError as error:
            raise FatalError(f"Неверный адрес TON: {address}") from error
    try:
        data = base64.urlsafe_b64decode(address.replace("+", "-").replace("/", "_"))
    except ValueError as error:
        raise FatalError(f"Неверный адрес TON: {address}") from error
    if len(data) != 36 or _crc16(data[:34]) != int.from_bytes(data[34:], "big"):
        raise FatalError(f"Неверный адрес TON: {address}")
    chain = int.from_bytes(data[1:2], "big", signed=True)
    return f"{chain}:{data[2:34].hex()}"


def ton_friendly(raw: str, bounceable: bool = False) -> str:
    """User-friendly form of a raw address: ``UQ…`` (as wallets show it) or ``EQ…``.

    Raises:
        FatalError: Not a raw TON address.
    """
    workchain, _, hex_part = ton_raw(raw).partition(":")
    tag = _BOUNCEABLE if bounceable else _NON_BOUNCEABLE
    body = bytes([tag]) + int(workchain).to_bytes(1, "big", signed=True) + bytes.fromhex(hex_part)
    return base64.urlsafe_b64encode(body + _crc16(body).to_bytes(2, "big")).decode()


def _same(first: str, second: str) -> bool:
    """Two forms of one address."""
    try:
        return ton_raw(first) == ton_raw(second)
    except FatalError:
        return False


class TonApiClient:
    """TonAPI v2."""

    def __init__(self, http: ExplorerHttp) -> None:
        """Init.

        Args:
            http: Requests to TonAPI.
        """
        self._http = http

    @staticmethod
    def _url(path: str) -> str:
        return f"{settings.EXPLORERS.TONAPI_URL.rstrip('/')}/{path}"

    @staticmethod
    def _headers(key: str) -> dict[str, str]:
        """Header of the key; without a key — the public limit of TonAPI."""
        return {"Authorization": f"Bearer {key}"} if key else {}

    async def balance(self, key: str, address: str, asset: AssetSpec) -> Decimal:
        """Balance of TON or a jetton in units of the asset (no jetton wallet — 0).

        Raises:
            FatalError: The key is rejected.
            RetryableError: TonAPI is unavailable or the answer is unexpected.
        """
        account = ton_raw(address)
        if asset.contract is None:
            data = await self._http.get(
                self._url(f"accounts/{account}"), headers=self._headers(key)
            )
            if data is None:
                return Decimal(0)  # never used: no account yet
            if not isinstance(data, dict) or "balance" not in data:
                raise RetryableError("TonAPI вернул неожиданный ответ о балансе")
            return from_raw(data["balance"], asset.decimals)
        data = await self._http.get(
            self._url(f"accounts/{account}/jettons"), headers=self._headers(key)
        )
        balances = data.get("balances") if isinstance(data, dict) else [] if data is None else None
        if not isinstance(balances, list):
            raise RetryableError("TonAPI вернул неожиданный ответ о токенах")
        for item in balances:
            if not isinstance(item, dict):
                continue
            jetton = item.get("jetton") or {}
            if _same(str(jetton.get("address", "")), asset.contract):
                return from_raw(
                    item.get("balance", "0"), int(jetton.get("decimals", asset.decimals))
                )
        return Decimal(0)

    async def transfers(
        self, key: str, address: str, asset: AssetSpec, since: datetime
    ) -> list[Transfer]:
        """Transfers of the asset to and from the address since a moment, newest first.

        Raises:
            FatalError: The key is rejected; too many events for the period.
            RetryableError: TonAPI is unavailable or the answer is unexpected.
        """
        account = ton_raw(address)
        result: list[Transfer] = []
        before: int | None = None
        for _ in range(settings.EXPLORERS.MAX_PAGES):
            params: dict[str, Any] = {"limit": PAGE_SIZE, "start_date": int(since.timestamp())}
            if before is not None:
                params["before_lt"] = before
            data = await self._http.get(
                self._url(f"accounts/{account}/events"), params=params, headers=self._headers(key)
            )
            events = data.get("events") if isinstance(data, dict) else [] if data is None else None
            if not isinstance(events, list):
                raise RetryableError("TonAPI вернул неожиданный ответ о переводах")
            for event in events:
                result.extend(self._event_transfers(event, account, asset, since))
            next_from = data.get("next_from") if isinstance(data, dict) else None
            if len(events) < PAGE_SIZE or not next_from:
                return result
            before = int(next_from)
        raise FatalError("Слишком много переводов за период: сократите период проверки")

    @staticmethod
    def _event_transfers(
        event: Any, account: str, asset: AssetSpec, since: datetime
    ) -> list[Transfer]:
        """Transfers of the asset in one event (an event may move several)."""
        if not isinstance(event, dict) or event.get("timestamp") is None:
            return []
        if event.get("in_progress"):
            return []  # not final yet: the next check sees it done
        moment = from_seconds(event["timestamp"])
        if moment < since:
            return []
        found: list[Transfer] = []
        for action in event.get("actions") or []:
            moved = _moved(action, asset)
            if moved is None:
                continue
            sender, recipient, amount = moved
            incoming = _same(recipient, account)
            if not incoming and not _same(sender, account):
                continue
            found.append(
                Transfer(
                    tx_hash=str(event.get("event_id", "")),
                    time=moment,
                    from_address=_display(sender),
                    to_address=_display(recipient),
                    amount=amount,
                    incoming=incoming,
                    success=action.get("status") == "ok",
                )
            )
        return found

    async def transaction(self, key: str, tx_hash: str) -> TxInfo | None:
        """Transfer of TON or of a jetton by the hash (the event id of TonAPI).

        Raises:
            FatalError: The key is rejected.
            RetryableError: TonAPI is unavailable.
        """
        data = await self._http.get(self._url(f"events/{tx_hash}"), headers=self._headers(key))
        if not isinstance(data, dict) or not data.get("event_id"):
            return None
        moment = from_seconds(data["timestamp"]) if data.get("timestamp") else None
        confirmed = not data.get("in_progress", False)
        for action in data.get("actions") or []:
            kind = action.get("type") if isinstance(action, dict) else None
            if kind not in ("TonTransfer", "JettonTransfer"):
                continue
            body = action.get(kind) or {}
            jetton = body.get("jetton") or {}
            decimals = 9 if kind == "TonTransfer" else int(jetton.get("decimals", 9))
            symbol = "TON" if kind == "TonTransfer" else str(jetton.get("symbol", ""))
            return TxInfo(
                tx_hash=tx_hash,
                success=action.get("status") == "ok" if confirmed else None,
                confirmed=confirmed,
                from_address=_display(_address(body.get("sender"))),
                to_address=_display(_address(body.get("recipient"))),
                amount=from_raw(body.get("amount", "0"), decimals),
                asset="USDT" if symbol.upper() in ("USD₮", "USDT") else symbol,
                time=moment,
            )
        # No transfer of TON or a jetton in it (a swap, a contract call): only its state.
        return TxInfo(
            tx_hash=tx_hash,
            success=None,
            confirmed=confirmed,
            from_address="",
            to_address="",
            amount=None,
            asset="",
            time=moment,
        )

    async def multisig_signers(self, key: str, address: str) -> int:
        """Multisig of TRON only.

        Raises:
            FatalError: Always: TON wallets have no Owner Permission.
        """
        raise FatalError("Проверка мультиподписи — только для кошельков TRON")

    async def usdt_blacklisted(self, key: str, address: str) -> bool:
        """The blacklist of the USDT contract is checked for TRON and Ethereum only.

        Raises:
            FatalError: Always for TON.
        """
        raise FatalError("Проверка блокировки USDT — только для TRON и Ethereum")


def _address(part: Any) -> str:
    """Address of ``sender`` / ``recipient`` of an action."""
    return str(part.get("address", "")) if isinstance(part, dict) else ""


def _display(raw: str) -> str:
    """Address as users see it (``UQ…``); an unreadable one stays as it came."""
    try:
        return ton_friendly(raw) if raw else ""
    except FatalError:
        return raw


def _moved(action: Any, asset: AssetSpec) -> tuple[str, str, Decimal] | None:
    """Sender, recipient and amount of an action that moves the asset; else ``None``."""
    if not isinstance(action, dict):
        return None
    if asset.contract is None:
        body = action.get("TonTransfer") if action.get("type") == "TonTransfer" else None
        if not isinstance(body, dict):
            return None
        amount = from_raw(body.get("amount", "0"), asset.decimals)
    else:
        body = action.get("JettonTransfer") if action.get("type") == "JettonTransfer" else None
        if not isinstance(body, dict):
            return None
        jetton = body.get("jetton") or {}
        if not _same(str(jetton.get("address", "")), asset.contract):
            return None  # another jetton, or a fake «USDT»
        amount = from_raw(body.get("amount", "0"), int(jetton.get("decimals", asset.decimals)))
    return _address(body.get("sender")), _address(body.get("recipient")), amount
