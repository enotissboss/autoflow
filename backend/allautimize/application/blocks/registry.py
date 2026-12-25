"""Registry of blocks by ``(type, version)``.

Old versions stay in the registry (CLAUDE.md §8): a node of an old version is run by its
own class. One registry per process (``Scope.APP``, registered in ``services/container.py``).
"""

from collections.abc import Iterable
from typing import Any

from allautimize.application.blocks.ai.ask import AskAi
from allautimize.application.blocks.ai.classify import AiClassify
from allautimize.application.blocks.ai.extract import AiExtract
from allautimize.application.blocks.ai.read_photo import ReadPhoto
from allautimize.application.blocks.ai.read_video import ReadVideo
from allautimize.application.blocks.amocrm.blocks import (
    AmoAddNote,
    AmoCreateLead,
    AmoCreateTask,
    AmoFindContact,
    AmoUpdateLeadStatus,
)
from allautimize.application.blocks.base import Block, BlockCategory, TriggerBlock
from allautimize.application.blocks.bitrix24.blocks import (
    BitrixAddComment,
    BitrixCreateDeal,
    BitrixCreateLead,
    BitrixCreateTask,
    BitrixFindContact,
    BitrixUpdateDealStage,
)
from allautimize.application.blocks.browser.actions import BrowserActions
from allautimize.application.blocks.conditions.all_any import AllAny
from allautimize.application.blocks.conditions.boolean import CheckBoolean
from allautimize.application.blocks.conditions.date_in_text import DateInText
from allautimize.application.blocks.conditions.message_content import MessageContent
from allautimize.application.blocks.conditions.number import CompareNumber
from allautimize.application.blocks.conditions.switch import Switch
from allautimize.application.blocks.conditions.text import CompareText
from allautimize.application.blocks.conditions.text_contains import TextContains
from allautimize.application.blocks.conditions.time_window import TimeWindow
from allautimize.application.blocks.crypto.addresses import MatchAddress
from allautimize.application.blocks.crypto.balance import WalletBalance
from allautimize.application.blocks.crypto.rates import CryptoRate
from allautimize.application.blocks.crypto.transaction import TransactionInfo
from allautimize.application.blocks.crypto.transfers import WalletTransfers
from allautimize.application.blocks.crypto.wait_transfer import WaitTransfer
from allautimize.application.blocks.crypto.wallet_check import WalletCheck
from allautimize.application.blocks.data.batch import BatchAdd, BatchTake
from allautimize.application.blocks.data.calculate import Calculate, RandomValue
from allautimize.application.blocks.data.dates import DateTimeBlock
from allautimize.application.blocks.data.files import ReadTable
from allautimize.application.blocks.data.keywords import FindKeywords
from allautimize.application.blocks.data.memory import Recall, Remember
from allautimize.application.blocks.data.pdf import ReadPdf
from allautimize.application.blocks.data.store import (
    StoreContains,
    StoreList,
    StoreObject,
    StoreSeen,
)
from allautimize.application.blocks.data.texts import (
    ExtractFromText,
    ExtractFromTextV2,
    SplitText,
    TransformText,
)
from allautimize.application.blocks.email.blocks import EmailReceived, SendEmail
from allautimize.application.blocks.flow.call import CalledTrigger, RunForEach
from allautimize.application.blocks.flow.pause import Pause
from allautimize.application.blocks.flow.stop import Stop
from allautimize.application.blocks.google_sheets.append_row import AppendRow
from allautimize.application.blocks.google_sheets.find_row import FindRow
from allautimize.application.blocks.google_sheets.read_range import ReadRange
from allautimize.application.blocks.google_sheets.update_row import DeleteRow, UpdateRow, WriteCell
from allautimize.application.blocks.http.request import HttpRequest
from allautimize.application.blocks.http.request_each import HttpRequestEach
from allautimize.application.blocks.jira.blocks import (
    JiraAttachments,
    JiraComments,
    JiraSearch,
    JiraSearchV2,
)
from allautimize.application.blocks.metrika.blocks import MetrikaConversion
from allautimize.application.blocks.metrika.report import MetrikaReport
from allautimize.application.blocks.notion.blocks import (
    NotionAddRow,
    NotionAppendText,
    NotionFindRows,
    NotionUpdateRow,
)
from allautimize.application.blocks.schedule.daily import DailySchedule, DailyScheduleV2
from allautimize.application.blocks.schedule.interval import IntervalSchedule
from allautimize.application.blocks.telegram.buttons import AskButtons, ButtonPressed
from allautimize.application.blocks.telegram.call import Call
from allautimize.application.blocks.telegram.chat_members import ChatMembers
from allautimize.application.blocks.telegram.each import AskEach, SendEach
from allautimize.application.blocks.telegram.get_message import GetMessage
from allautimize.application.blocks.telegram.history import ReadHistory, ReadHistoryV2
from allautimize.application.blocks.telegram.manage import (
    DeleteMessage,
    EditMessage,
    ForwardMessage,
    SetReaction,
)
from allautimize.application.blocks.telegram.message_received import (
    MessageReceived,
    MessageReceivedV2,
    MessageReceivedV3,
)
from allautimize.application.blocks.telegram.reaction_received import ReactionReceived
from allautimize.application.blocks.telegram.send_message import SendMessage
from allautimize.application.blocks.telegram.send_photo import SendPhoto
from allautimize.application.blocks.telegram.wait_message import WaitMessage
from allautimize.application.blocks.telegram.wait_reaction import WaitReaction
from allautimize.application.blocks.transform.filter_list import FilterList
from allautimize.application.blocks.transform.format_list import FormatList
from allautimize.application.blocks.transform.lists import (
    ListAggregate,
    ListChanges,
    ListCompare,
    ListFind,
    ListSort,
    ListUnique,
)

__all__ = ["AnyBlock", "BlockRegistry", "default_registry"]

#: Any block: settings and output types differ from block to block.
AnyBlock = Block[Any, Any]

#: dict[BlockCategory, int]: Order of categories in the palette.
_CATEGORY_ORDER = {
    BlockCategory.TRIGGER: 0,
    BlockCategory.CONDITION: 1,
    BlockCategory.ACTION: 2,
    BlockCategory.TRANSFORM: 3,
}


class BlockRegistry:
    """Known blocks."""

    def __init__(self, blocks: Iterable[AnyBlock]) -> None:
        """Init registry.

        Args:
            blocks: Instances of the blocks.

        Raises:
            ValueError: Two blocks with the same type and version.
        """
        self._blocks: dict[tuple[str, int], AnyBlock] = {}
        for block in blocks:
            key = (block.type, block.version)
            if key in self._blocks:
                raise ValueError(f"Block {block.type} v{block.version} is registered twice.")
            self._blocks[key] = block

    def get(self, type_: str, version: int) -> AnyBlock | None:
        """Block of a node, or ``None`` if it is unknown."""
        return self._blocks.get((type_, version))

    def is_trigger(self, type_: str, version: int) -> bool:
        """Whether the block of a node is a trigger."""
        return isinstance(self.get(type_, version), TriggerBlock)

    def all(self) -> list[AnyBlock]:
        """All blocks in the palette order: by category, type and version."""
        return sorted(
            self._blocks.values(),
            key=lambda block: (_CATEGORY_ORDER[block.category], block.type, block.version),
        )


def default_registry() -> BlockRegistry:
    """Registry with all blocks of the project. New blocks are added here."""
    return BlockRegistry(
        [
            DailySchedule(),
            DailyScheduleV2(),
            IntervalSchedule(),
            ReactionReceived(),
            ButtonPressed(),
            MessageReceived(),
            MessageReceivedV2(),
            MessageReceivedV3(),
            EmailReceived(),
            TextContains(),
            CompareText(),
            MessageContent(),
            CompareNumber(),
            CheckBoolean(),
            TimeWindow(),
            DateInText(),
            AllAny(),
            Switch(),
            SendMessage(),
            SendEach(),
            SendPhoto(),
            EditMessage(),
            DeleteMessage(),
            SetReaction(),
            ForwardMessage(),
            ReadHistory(),
            ReadHistoryV2(),
            GetMessage(),
            ChatMembers(),
            Call(),
            Pause(),
            RunForEach(),
            CalledTrigger(),
            AskButtons(),
            AskEach(),
            WaitMessage(),
            WaitReaction(),
            ReadRange(),
            AppendRow(),
            FindRow(),
            UpdateRow(),
            WriteCell(),
            DeleteRow(),
            Calculate(),
            TransformText(),
            SplitText(),
            ExtractFromText(),
            ExtractFromTextV2(),
            FindKeywords(),
            DateTimeBlock(),
            RandomValue(),
            Remember(),
            Recall(),
            StoreList(),
            BatchAdd(),
            BatchTake(),
            StoreContains(),
            StoreSeen(),
            StoreObject(),
            FilterList(),
            FormatList(),
            ListAggregate(),
            ListSort(),
            ListFind(),
            ListUnique(),
            ListCompare(),
            ListChanges(),
            AskAi(),
            AiExtract(),
            ReadPhoto(),
            ReadVideo(),
            AiClassify(),
            HttpRequest(),
            HttpRequestEach(),
            BrowserActions(),
            SendEmail(),
            BitrixCreateLead(),
            BitrixCreateDeal(),
            BitrixFindContact(),
            BitrixUpdateDealStage(),
            BitrixAddComment(),
            BitrixCreateTask(),
            NotionAddRow(),
            NotionFindRows(),
            NotionUpdateRow(),
            NotionAppendText(),
            AmoCreateLead(),
            AmoFindContact(),
            AmoUpdateLeadStatus(),
            AmoAddNote(),
            AmoCreateTask(),
            JiraSearch(),
            JiraSearchV2(),
            JiraComments(),
            JiraAttachments(),
            ReadTable(),
            ReadPdf(),
            MetrikaConversion(),
            MetrikaReport(),
            WalletBalance(),
            WalletTransfers(),
            TransactionInfo(),
            WalletCheck(),
            CryptoRate(),
            MatchAddress(),
            WaitTransfer(),
            Stop(),
        ]
    )
