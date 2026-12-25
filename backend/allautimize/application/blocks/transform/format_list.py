"""Transform ``transform.format_list``: a text of a list, one line per element.

The template of a line has ``{{ item.… }}`` (the element) and ``{{ index }}`` (its number from
1); templates of earlier nodes work in it too. The text goes to «Отправить сообщение».
"""

from typing import Any, ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    choice_field,
    template_field,
)
from allautimize.application.blocks.transform.filter_list import MAX_ITEMS
from allautimize.application.blocks.values import (
    ListValue,
    as_text,
    list_template_field,
    render_items,
)

__all__ = ["FormatList", "FormatListSettings", "FormatListOutput"]

#: dict[str, str]: Separators of the lines → titles in the form.
SEPARATORS = {
    "\n": "С новой строки",
    "\n\n": "Через пустую строку",
    ", ": "Через запятую",
    "; ": "Через точку с запятой",
}


class FormatListSettings(BlockSettings):
    """Settings of ``transform.format_list``."""

    items: ListValue = list_template_field("Список", examples=["{{ n4.items }}"])
    template: str = template_field(
        "Шаблон строки",
        default="{{ item }}",
        min_length=1,
        max_length=2000,
        examples=["{{ index }}. {{ item.address }} — {{ item.balance }}"],
        description="{{ item.поле }} — элемент списка, {{ index }} — его номер",
    )
    separator: str = choice_field("Разделитель строк", SEPARATORS, "\n")
    header: str = template_field("Заголовок (необязательно)", default="", max_length=2000)
    footer: str = template_field("Подпись в конце (необязательно)", default="", max_length=2000)
    empty_text: str = template_field(
        "Текст, если список пуст", default="", max_length=2000, examples=["Нарушений нет"]
    )
    max_lines: int = Field(default=100, ge=1, le=MAX_ITEMS, title="Не больше строк")


class FormatListOutput(BlockOutput):
    """Output of ``transform.format_list``."""

    text: str = Field(title="Текст")
    count: int = Field(title="Сколько элементов в списке")
    shown: int = Field(title="Сколько попало в текст")


class FormatList(Block[FormatListSettings, FormatListOutput]):
    """Makes a text of a list: a line per element by a template."""

    type: ClassVar[str] = "transform.format_list"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "separator",
            "header",
            "footer",
            "empty_text",
            "max_lines",
        }
    )
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "Текст по списку"
    description: ClassVar[str] = (
        "Собирает текст из списка: строка на каждый элемент по шаблону, "
        "заголовок и подпись — например, для сообщения в Telegram."
    )
    timeout: ClassVar[float] = 10.0
    item_template_fields: ClassVar[frozenset[str]] = frozenset({"template"})
    Settings = FormatListSettings
    Output = FormatListOutput

    async def run(
        self, settings: FormatListSettings, ctx: ExecutionContext
    ) -> BlockResult[FormatListOutput]:
        """Render the line of every element (up to ``max_lines``) and join them.

        Raises:
            FatalError: The list is too long, or an element has no field of the template.
        """
        if len(settings.items) > MAX_ITEMS:
            raise FatalError(f"Слишком длинный список: {len(settings.items)} > {MAX_ITEMS}")
        shown = settings.items[: settings.max_lines]
        lines: list[str] = []
        for index, item in enumerate(shown, start=1):
            data: dict[str, Any] = {"item": item, "index": index}
            try:
                line = render_items(settings.template, data)
            except FatalError as error:
                raise FatalError(f"Элемент {index}: {error.message}") from error
            # A template of one {{ item }} keeps the type of the element.
            lines.append(line if isinstance(line, str) else as_text(line))
        if not settings.items:
            text = settings.empty_text
        else:
            hidden = len(settings.items) - len(shown)
            body = settings.separator.join(lines)
            if hidden:
                body += f"{settings.separator}… и ещё {hidden}"
            text = "\n".join(part for part in (settings.header, body, settings.footer) if part)
        return BlockResult(FormatListOutput(text=text, count=len(settings.items), shown=len(shown)))
