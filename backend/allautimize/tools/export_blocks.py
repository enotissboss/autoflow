"""Справочник блоков для Docs сайта (ТЗ «удобство», п. 7): ``frontend/docs/blocks.json``.

Docs собираются статически, без бэкенда, поэтому каталог выгружается в репозиторий; тест
``tests/test_docs_blocks.py`` падает, если файл устарел. Обновить из ``backend``:
``uv run python -m allautimize.tools.export_blocks ../frontend/docs/blocks.json``.
"""

import json
import sys
from pathlib import Path
from typing import Any

from allautimize.application.blocks.registry import BlockRegistry, default_registry

__all__ = ["export_blocks", "SECTIONS"]

#: list[tuple[str, str]]: Страницы справочника: slug и название — по странице на группу блоков.
SECTIONS = [
    ("triggers", "Триггеры"),
    ("telegram", "Telegram"),
    ("conditions", "Условия"),
    ("google-sheets", "Google Таблицы"),
    ("data", "Данные"),
    ("ai", "ИИ"),
    ("crypto", "Крипто"),
    ("browser", "Сайты"),
    ("integrations", "Интеграции"),
]
_BY_PREFIX = {
    "telegram": "telegram",
    "condition": "conditions",
    "google_sheets": "google-sheets",
    "data": "data",
    "flow": "data",
    "transform": "data",
    "crypto": "crypto",
    "browser": "browser",
    "ai": "ai",
    "http": "integrations",
    "email": "integrations",
    "bitrix24": "integrations",
    "notion": "integrations",
    "amocrm": "integrations",
    "metrika": "integrations",
}
#: int: Глубина путей выходов в справочнике (``message.chat.id`` — 3).
_DEPTH = 3


def _section(registry: BlockRegistry, type_: str, version: int) -> str:
    if registry.is_trigger(type_, version):
        return "triggers"
    return _BY_PREFIX.get(type_.split(".")[0], "data")


def _settings(schema: dict[str, Any]) -> list[dict[str, Any]]:
    required = set(schema.get("required") or [])
    fields = []
    for name, prop in (schema.get("properties") or {}).items():
        if prop.get("x-hidden"):
            continue
        fields.append(
            {
                "name": name,
                "title": prop.get("title") or name,
                "description": prop.get("description") or "",
                "required": name in required,
            }
        )
    return fields


def _outputs(schema: dict[str, Any], prefix: str = "", depth: int = 1) -> list[dict[str, str]]:
    paths: list[dict[str, str]] = []
    for name, prop in (schema.get("properties") or {}).items():
        path = f"{prefix}{name}"
        title = prop.get("description") or prop.get("title") or ""
        # Технические заголовки pydantic («Message Id») не помогают — оставляем только русские.
        if title and title.isascii():
            title = ""
        paths.append({"path": path, "title": title})
        if prop.get("type") == "object" and depth < _DEPTH:
            paths += _outputs(prop, f"{path}.", depth + 1)
    return paths


def export_blocks(registry: BlockRegistry) -> dict[str, Any]:
    """Каталог для Docs: последняя версия каждого блока, по страницам справочника."""
    latest: dict[str, Any] = {}
    for block in registry.all():
        if block.type not in latest or block.version > latest[block.type].version:
            latest[block.type] = block
    pages: dict[str, list[dict[str, Any]]] = {slug: [] for slug, _ in SECTIONS}
    for block in sorted(latest.values(), key=lambda b: b.type):
        pages[_section(registry, block.type, block.version)].append(
            {
                "type": block.type,
                "version": block.version,
                "title": block.title,
                "description": block.description,
                "credential_type": block.credential_type,
                "settings": _settings(block.settings_schema()),
                "outputs": _outputs(block.output_schema()),
                "ports": [{"id": p.id, "title": p.title} for p in block.ports],
            }
        )
    return {
        "count": len(latest),
        "sections": [
            {"slug": slug, "title": title, "blocks": pages[slug]} for slug, title in SECTIONS
        ],
    }


def render(registry: BlockRegistry) -> str:
    """Текст файла (стабильный: одинаковый каталог — одинаковые байты)."""
    return json.dumps(export_blocks(registry), ensure_ascii=False, indent=1) + "\n"


if __name__ == "__main__":
    Path(sys.argv[1]).write_text(render(default_registry()), encoding="utf-8")
