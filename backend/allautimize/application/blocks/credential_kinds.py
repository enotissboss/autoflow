"""Telegram credential types and the type that accepts either of them.

A Telegram block works with a bot (``telegram_bot``, Bot API) or with an account of a person
(``telegram_user``, a userbot over MTProto). A block or a field that accepts both has the type
``telegram``; bot-only blocks (buttons, reactions received) keep ``telegram_bot``.
"""

__all__ = [
    "TELEGRAM_BOT_CREDENTIAL",
    "TELEGRAM_USER_CREDENTIAL",
    "TELEGRAM_CREDENTIAL",
    "accepted_types",
    "fits",
    "overlaps",
    "API_KEY_CREDENTIAL",
    "EMAIL_CREDENTIAL",
    "BITRIX24_CREDENTIAL",
    "NOTION_CREDENTIAL",
    "AMOCRM_CREDENTIAL",
    "METRIKA_CREDENTIAL",
    "TRONSCAN_CREDENTIAL",
    "ETHERSCAN_CREDENTIAL",
    "TONAPI_CREDENTIAL",
    "JIRA_CREDENTIAL",
]

#: str: Type of the credential with a Telegram bot token.
TELEGRAM_BOT_CREDENTIAL = "telegram_bot"
#: str: Type of the credential with a session of a Telegram account (userbot).
TELEGRAM_USER_CREDENTIAL = "telegram_user"
#: str: Type of a field that accepts a bot or an account; no credential has it itself.
TELEGRAM_CREDENTIAL = "telegram"

#: dict[str, frozenset[str]]: Type of a field → the types of credentials it accepts.
_FAMILIES = {
    TELEGRAM_CREDENTIAL: frozenset({TELEGRAM_BOT_CREDENTIAL, TELEGRAM_USER_CREDENTIAL}),
}


def accepted_types(needed: str) -> frozenset[str]:
    """Types of credentials a field of the type ``needed`` accepts."""
    return _FAMILIES.get(needed, frozenset({needed}))


def fits(needed: str | None, actual: str) -> bool:
    """A credential of the type ``actual`` may be chosen in a field of the type ``needed``."""
    return needed is None or actual in accepted_types(needed)


def overlaps(first: str, second: str) -> bool:
    """Fields of the two types accept some credential type in common (a bot for a photo)."""
    return bool(accepted_types(first) & accepted_types(second))


#: str: Key of any HTTP API («HTTP-запрос»): the secret, how it is sent, the allowed domain.
API_KEY_CREDENTIAL = "api_key"
#: str: Mailbox: SMTP to send, IMAP to read.
EMAIL_CREDENTIAL = "email"
#: str: Incoming webhook of a Bitrix24 portal.
BITRIX24_CREDENTIAL = "bitrix24"
#: str: Token of a Notion internal integration.
NOTION_CREDENTIAL = "notion"
#: str: amoCRM account and a long-lived token of a private integration.
AMOCRM_CREDENTIAL = "amocrm"
#: str: Jira: the address and a token (Data Center — Personal Access Token, Cloud — email and
#: API token).
JIRA_CREDENTIAL = "jira"
#: str: OAuth token of Yandex Metrica and a counter.
METRIKA_CREDENTIAL = "yandex_metrika"
#: str: API key of Tronscan (TRON addresses of the «Крипто» blocks).
TRONSCAN_CREDENTIAL = "tronscan"
#: str: Key of TonAPI (TON); without it TonAPI answers at its public limit.
TONAPI_CREDENTIAL = "tonapi"
#: str: API key of Etherscan (Ethereum addresses of the «Крипто» blocks).
ETHERSCAN_CREDENTIAL = "etherscan"
