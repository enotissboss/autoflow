"""Models of event object."""

from datetime import datetime
from pydantic import Field, StrictStr

from allautimize.core.models.base import BaseEnum, BaseModel
from allautimize.core.models.base.optional_field import create_optional_fields_class

__all__ = [
    "Chat",
    "Account",
    "Media",
    "DownloadedMedia",
    "MessageStatus",
    "MessageSender",
    "MediaType",
    "ChatType",
]


class ChatType(str, BaseEnum):
    """Chat type."""

    CHAT_TYPE_PRIVATE = "CHAT_TYPE_PRIVATE"
    CHAT_TYPE_GROUP = "CHAT_TYPE_GROUP"
    CHAT_TYPE_SUPERGROUP = "CHAT_TYPE_SUPERGROUP"


class MessageStatus(str, BaseEnum):
    """Message status."""

    MESSAGE_STATUS_CREATED = "MESSAGE_STATUS_CREATED"
    MESSAGE_STATUS_UPDATED = "MESSAGE_STATUS_UPDATED"
    MESSAGE_STATUS_DELETED = "MESSAGE_STATUS_DELETED"


class MessageSender(str, BaseEnum):
    """Message sender."""

    MESSAGE_SENDER_CLIENT = "MESSAGE_SENDER_CLIENT"
    MESSAGE_SENDER_MANAGER = "MESSAGE_SENDER_MANAGER"
    MESSAGE_SENDER_BOT = "MESSAGE_SENDER_BOT"


class MediaType(str, BaseEnum):
    """Media type."""

    MEDIA_TYPE_PHOTO = "MEDIA_TYPE_PHOTO"
    MEDIA_TYPE_STICKER = "MEDIA_TYPE_STICKER"
    MEDIA_TYPE_DOCUMENT = "MEDIA_TYPE_DOCUMENT"
    MEDIA_TYPE_VOICE = "MEDIA_TYPE_VOICE"
    MEDIA_TYPE_VIDEO = "MEDIA_TYPE_VIDEO"
    MEDIA_TYPE_VIDEO_NOTE = "MEDIA_TYPE_VIDEO_NOTE"
    MEDIA_TYPE_AUDIO = "MEDIA_TYPE_AUDIO"
    MEDIA_TYPE_ANIMATION = "MEDIA_TYPE_ANIMATION"


class BaseEvent(BaseModel):
    """Base model for event."""


class EventFields:
    """Event fields."""

    # Base fields.
    bot_account = Field(description="Bot account model.")
    # Chat fields.
    chat = Field(description="Chat model.")
    chat_telegram_id = Field(description="Chat telegram id.", examples=[123456])
    chat_username = Field(description="Chat username.", examples=["Oleg"])
    chat_first_name = Field(description="Chat first name.", examples=["Ol"])
    chat_last_name = Field(description="Chat last name.", examples=["Leg"])
    chat_title = Field(description="Chat title.", examples=["test group"])
    chat_type_name = Field(description="Chat type name.", examples=[ChatType.CHAT_TYPE_PRIVATE])
    # Account fields.
    account = Field(description="Account model.")
    account_telegram_id = Field(description="Account telegram id.", examples=[123456])
    account_username = Field(description="Account username.", examples=["Oleg"])
    account_first_name = Field(description="Account first name.", examples=["Ol"])
    account_last_name = Field(description="Account last name.", examples=["Leg"])
    # Media fields.
    media = Field(description="Media model.")
    media_file_id = Field(description="Media file id.", examples=["a123b456"])
    media_file_unique_id = Field(description="Media file unique id.", examples=["a123b456"])
    media_type_name = Field(description="Media type name.", examples=[MediaType.MEDIA_TYPE_VIDEO])
    # Message fields.
    message = Field(description="Message model.")
    message_telegram_id = Field(description="Message telegram id.", examples=[123456])
    message_telegram_ids = Field(description="Message telegram ids.", examples=[[123456]])
    message_from_account = Field(description="Message from account model.")
    message_body = Field(description="Message body", examples=["Hi!"])
    message_created_at = Field(description="Message created at.", examples=[datetime.now()])
    message_updated_at = Field(description="Message updated at.", examples=[datetime.now()])
    message_status_name = Field(
        description="Message status name.",
        examples=[MessageStatus.MESSAGE_STATUS_CREATED],
    )
    message_sender_name = Field(
        description="Message sender.", examples=[MessageSender.MESSAGE_SENDER_CLIENT]
    )
    message_is_system = Field(description="Message is system.", examples=[True])
    bot_is_answer = Field(description="Bot is answer.", examples=[False])


OptionalEventFields = create_optional_fields_class(EventFields)


class Account(BaseEvent):
    """Account model."""

    account_telegram_id: int = EventFields.account_telegram_id
    account_username: StrictStr | None = OptionalEventFields.account_username
    account_first_name: StrictStr | None = OptionalEventFields.account_first_name
    account_last_name: StrictStr | None = OptionalEventFields.account_last_name


class Chat(BaseEvent):
    """Chat model."""

    chat_telegram_id: int = EventFields.chat_telegram_id
    account: Account | None = OptionalEventFields.account
    chat_username: StrictStr | None = OptionalEventFields.chat_username
    chat_first_name: StrictStr | None = OptionalEventFields.chat_first_name
    chat_last_name: StrictStr | None = OptionalEventFields.chat_last_name
    chat_title: StrictStr | None = OptionalEventFields.chat_title
    chat_type_name: ChatType | None = OptionalEventFields.chat_type_name


class Media(BaseEvent):
    """Media model."""

    media_file_id: StrictStr = EventFields.media_file_id
    media_file_unique_id: StrictStr = EventFields.media_file_unique_id
    media_type_name: MediaType = EventFields.media_type_name


class DownloadedMedia(Media):
    """Downloaded media model."""

    media_file_bytes: bytes = Field(description="Raw media file bytes.", examples=[b"1234567890"])
