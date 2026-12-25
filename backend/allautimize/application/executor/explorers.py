"""Blockchain explorers for the «Крипто» blocks: keys of the owner and rate limits.

The explorers have fixed addresses (``EXPLORERS__*`` settings), so their clients are plain
HTTP clients, not the SSRF-safe one of «HTTP-запрос». A key is a credential of the owner of
the automation (``tronscan`` / ``etherscan`` / ``tonapi``); Bitcoin needs none, TON works
without one at the public limit. Every request waits for a
slot of the rate limit of its key (Bitcoin — of the whole service), shared by all executor
instances.
"""

from datetime import datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from allautimize.application.blocks.base import ChainExplorer, FatalError, RetryableError
from allautimize.application.blocks.credential_kinds import (
    ETHERSCAN_CREDENTIAL,
    TONAPI_CREDENTIAL,
    TRONSCAN_CREDENTIAL,
)
from allautimize.application.clients.blockchain_info import BlockchainInfoClient
from allautimize.application.clients.etherscan import EtherscanClient
from allautimize.application.clients.tonapi import TonApiClient
from allautimize.application.clients.tronscan import TronscanClient
from allautimize.application.models.app.crypto import AssetSpec, Network, Transfer, TxInfo
from allautimize.application.models.db.waits import Wait
from allautimize.application.repositories.postgresql.transfer_claims import TransferClaimRepository
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.core.settings import settings

__all__ = ["ExplorerClients", "BoundExplorer", "explorer_of", "PollRunContext"]

#: dict[str, str]: Credential type → its name on the site, for errors.
_TYPE_TITLES = {TRONSCAN_CREDENTIAL: "Tronscan", ETHERSCAN_CREDENTIAL: "Etherscan"}


class _Secrets(Protocol):
    """Secrets of credentials of the owner (``executor.context.CredentialSecrets``)."""

    async def data(self, credential_id: UUID, owner_id: UUID, type_: str) -> dict[str, Any]:
        """Secret fields of a credential of the owner of the given type."""
        ...


class ExplorerClient(Protocol):
    """Client of one explorer: the methods of ``ChainExplorer`` with the key first."""

    async def balance(self, key: str, address: str, asset: AssetSpec) -> Decimal:
        """Balance of an asset; see ``ChainExplorer.balance``."""
        ...

    async def transfers(
        self, key: str, address: str, asset: AssetSpec, since: datetime
    ) -> list[Transfer]:
        """Transfers since a moment; see ``ChainExplorer.transfers``."""
        ...

    async def transaction(self, key: str, tx_hash: str) -> TxInfo | None:
        """Transaction by hash; see ``ChainExplorer.transaction``."""
        ...

    async def multisig_signers(self, key: str, address: str) -> int:
        """Keys of the Owner Permission; see ``ChainExplorer.multisig_signers``."""
        ...

    async def usdt_blacklisted(self, key: str, address: str) -> bool:
        """USDT frozen; see ``ChainExplorer.usdt_blacklisted``."""
        ...


class ExplorerClients:
    """Clients of the explorers of the process, for the context of a run."""

    def __init__(
        self,
        tronscan: TronscanClient,
        etherscan: EtherscanClient,
        bitcoin: BlockchainInfoClient,
        ton: TonApiClient,
    ) -> None:
        """Init.

        Args:
            tronscan: TRON.
            etherscan: Ethereum.
            bitcoin: Bitcoin.
            ton: TON.
        """
        self.tronscan = tronscan
        self.etherscan = etherscan
        self.bitcoin = bitcoin
        self.ton = ton


class BoundExplorer:
    """Explorer of a network with a key: :class:`ChainExplorer` for blocks.

    Every request waits for a slot of the rate limit of its key (Bitcoin: of the whole
    service); no slot in :attr:`MAX_WAIT` — a temporary error.
    """

    #: float: Longest wait for a free slot, seconds.
    MAX_WAIT = 30.0

    def __init__(
        self, client: ExplorerClient, key: str, limiter: RateLimiter, slot: str, per_second: int
    ) -> None:
        """Init.

        Args:
            client: Client of the explorer.
            key: API key (empty for Bitcoin).
            limiter: Rate limits in Redis.
            slot: Key of the rate limit: of the credential, or of the network.
            per_second: Requests a second.
        """
        self._client = client
        self._key = key
        self._limiter = limiter
        self._slot_key = slot
        self._per_second = per_second

    async def _slot(self) -> None:
        if not await self._limiter.wait_for_slot(
            self._slot_key, self._per_second, 1, self.MAX_WAIT
        ):
            raise RetryableError("Обозреватель: слишком много запросов, повторите позже")

    async def balance(self, address: str, asset: AssetSpec) -> Decimal:
        """See :meth:`ChainExplorer.balance`."""
        await self._slot()
        return await self._client.balance(self._key, address, asset)

    async def transfers(self, address: str, asset: AssetSpec, since: datetime) -> list[Transfer]:
        """See :meth:`ChainExplorer.transfers`."""
        await self._slot()
        return await self._client.transfers(self._key, address, asset, since)

    async def transaction(self, tx_hash: str) -> TxInfo | None:
        """See :meth:`ChainExplorer.transaction`."""
        await self._slot()
        return await self._client.transaction(self._key, tx_hash)

    async def multisig_signers(self, address: str) -> int:
        """See :meth:`ChainExplorer.multisig_signers`."""
        await self._slot()
        return await self._client.multisig_signers(self._key, address)

    async def usdt_blacklisted(self, address: str) -> bool:
        """See :meth:`ChainExplorer.usdt_blacklisted`."""
        await self._slot()
        return await self._client.usdt_blacklisted(self._key, address)


async def explorer_of(
    network: Network,
    credential_id: UUID | None,
    owner_id: UUID,
    secrets: _Secrets,
    explorers: ExplorerClients,
    limiter: RateLimiter,
) -> ChainExplorer:
    """Explorer of a network with the key of a credential of the owner (Bitcoin — no key).

    Raises:
        FatalError: The network needs a key and none is chosen, or the credential is not the
            owner's, of another type, or unreadable.
    """
    limits = settings.EXPLORERS
    if network == Network.BITCOIN:
        return BoundExplorer(
            explorers.bitcoin, "", limiter, "explorer:bitcoin", limits.BITCOIN_PER_SECOND
        )
    if network == Network.TON:
        if credential_id is None:  # the public limit of TonAPI, shared by the whole service
            return BoundExplorer(
                explorers.ton, "", limiter, "explorer:ton", limits.TONAPI_PER_SECOND
            )
        data = await secrets.data(credential_id, owner_id, TONAPI_CREDENTIAL)
        return BoundExplorer(
            explorers.ton,
            str(data["api_key"]),
            limiter,
            f"explorer:{TONAPI_CREDENTIAL}:{credential_id}",
            limits.TONAPI_PER_SECOND,
        )
    client: ExplorerClient
    if network == Network.TRON:
        type_, client, per_second = (
            TRONSCAN_CREDENTIAL,
            explorers.tronscan,
            limits.TRONSCAN_PER_SECOND,
        )
    else:
        type_, client, per_second = (
            ETHERSCAN_CREDENTIAL,
            explorers.etherscan,
            limits.ETHERSCAN_PER_SECOND,
        )
    if credential_id is None:
        raise FatalError(
            f"Для адресов {network.value} выберите подключение «{_TYPE_TITLES[type_]}»"
        )
    data = await secrets.data(credential_id, owner_id, type_)
    return BoundExplorer(
        client, str(data["api_key"]), limiter, f"explorer:{type_}:{credential_id}", per_second
    )


class PollRunContext:
    """Context of one check of a polling wait (``PollContext`` of ``blocks/base.py``).

    Keys of the explorers are of the owner of the automation only, as in a run.
    """

    def __init__(
        self,
        wait: Wait,
        automation_id: UUID,
        secrets: _Secrets,
        explorers: ExplorerClients,
        limiter: RateLimiter,
        claims: TransferClaimRepository,
    ) -> None:
        """Init.

        Args:
            wait: The wait being checked.
            automation_id: Automation of its run.
            secrets: Secrets of the owner's credentials.
            explorers: Clients of the blockchain explorers.
            limiter: Rate limits of the explorers.
            claims: Transfers counted by waits.
        """
        self.automation_id = automation_id
        self.execution_id = wait.execution_id
        self.owner_id = wait.owner_id
        self.waiting_since = wait.created_at
        self._secrets = secrets
        self._explorers = explorers
        self._limiter = limiter
        self._claims = claims

    async def explorer(self, network: Network, credential_id: UUID | None) -> ChainExplorer:
        """Explorer with a key of the owner; see ``RunContext.explorer``."""
        return await explorer_of(
            network, credential_id, self.owner_id, self._secrets, self._explorers, self._limiter
        )

    async def claim(self, tx_hash: str) -> bool:
        """Count a transaction for this run; ``False`` — another run of the automation has it."""
        return await self._claims.claim(self.automation_id, tx_hash, self.execution_id)
