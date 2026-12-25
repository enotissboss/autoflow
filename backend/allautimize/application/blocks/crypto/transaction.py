"""Action ``crypto.transaction``: a transaction by its hash — found or not, its amount.

Two outputs: «Найдена» and «Не найдена»; the hash usually comes from a screenshot read by the AI
(``{{ n2.data.hash }}``).
"""

from typing import ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    Port,
    choice_field,
    template_field,
)
from allautimize.application.blocks.crypto.base import ExplorerKeys
from allautimize.application.blocks.values import TextValue
from allautimize.application.models.app.crypto import Network, tx_url

__all__ = ["TransactionInfo", "TransactionSettings", "TransactionOutput"]

#: dict[str, str]: Networks → titles (a hash does not tell its network).
NETWORKS = {
    Network.TRON.value: "TRON (Tronscan)",
    Network.ETHEREUM.value: "Ethereum (Etherscan)",
    Network.BITCOIN.value: "Bitcoin",
    Network.TON.value: "TON (TonAPI)",
}


class TransactionSettings(ExplorerKeys):
    """Settings of ``crypto.transaction``."""

    network: str = choice_field("Сеть", NETWORKS, Network.TRON.value)
    tx_hash: TextValue = template_field(
        "Хэш транзакции", min_length=1, examples=["{{ n2.data.hash }}"]
    )


class TransactionOutput(BlockOutput):
    """Output of ``crypto.transaction``."""

    found: bool = Field(title="Найдена")
    success: bool | None = Field(default=None, title="Успешна (не отменена)")
    confirmed: bool = Field(default=False, title="Подтверждена сетью")
    from_address: str = Field(default="", alias="from", title="Отправитель")
    to_address: str = Field(default="", alias="to", title="Получатель")
    amount: float | None = Field(default=None, title="Сумма")
    asset: str = Field(default="", title="Актив (USDT, TRX…)")
    time: str = Field(default="", title="Время (ISO)")
    url: str = Field(default="", title="Ссылка на обозреватель")


class TransactionInfo(Block[TransactionSettings, TransactionOutput]):
    """Finds a transaction by its hash."""

    type: ClassVar[str] = "crypto.transaction"
    version: ClassVar[int] = 1
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Транзакция по хэшу"
    description: ClassVar[str] = (
        "Ищет транзакцию по хэшу в TRON, Ethereum или Bitcoin: отправитель, получатель, сумма, "
        "подтверждена ли. Выходы «Найдена» и «Не найдена»."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port("found", "Найдена"), Port("not_found", "Не найдена"))
    Settings = TransactionSettings
    Output = TransactionOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"asset", "time", "url"})

    async def run(
        self, settings: TransactionSettings, ctx: ExecutionContext
    ) -> BlockResult[TransactionOutput]:
        """Ask the explorer of the network.

        Raises:
            FatalError: No key for the network, the key is rejected.
            RetryableError: The explorer is unavailable.
        """
        network = Network(settings.network)
        explorer = await ctx.explorer(network, settings.credential_for(network))
        tx_hash = settings.tx_hash.strip()
        info = await explorer.transaction(tx_hash)
        if info is None:
            return BlockResult(TransactionOutput(found=False), "not_found")
        output = TransactionOutput.model_validate(
            {
                "found": True,
                "success": info.success,
                "confirmed": info.confirmed,
                "from": info.from_address,
                "to": info.to_address,
                "amount": float(info.amount) if info.amount is not None else None,
                "asset": info.asset,
                "time": info.time.isoformat() if info.time else "",
                "url": tx_url(network, tx_hash),
            }
        )
        return BlockResult(output, "found")
