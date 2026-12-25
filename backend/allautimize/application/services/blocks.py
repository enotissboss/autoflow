"""Catalog of blocks for the schema editor."""

from allautimize.application.blocks.registry import BlockRegistry
from allautimize.application.models.api.blocks import (
    BlockCategory,
    BlockDefinition,
    BlockPort,
    BlockPortOptions,
)

__all__ = ["BlockService"]


class BlockService:
    """Builds the palette of blocks from the registry."""

    def __init__(self, registry: BlockRegistry) -> None:
        """Init service.

        Args:
            registry: Known blocks.
        """
        self._registry = registry

    def list_definitions(self) -> list[BlockDefinition]:
        """All blocks, old versions too: a node of an old version still needs its form."""
        return [
            BlockDefinition(
                type=block.type,
                version=block.version,
                category=BlockCategory(block.category),
                title=block.title,
                description=block.description,
                credential_type=block.credential_type,
                ports=[BlockPort(id=port.id, title=port.title) for port in block.ports_for({})],
                port_options=(
                    BlockPortOptions(
                        setting=block.port_options.setting,
                        prefix=block.port_options.prefix,
                        extra=[BlockPort(id=p.id, title=p.title) for p in block.port_options.extra],
                        limit=block.port_options.limit,
                    )
                    if block.port_options is not None
                    else None
                ),
                settings_schema=block.settings_schema(),
                output_schema=block.output_schema(),
            )
            for block in self._registry.all()
        ]
