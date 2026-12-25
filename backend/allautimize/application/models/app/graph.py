"""Graph of an automation schema (contract schemas ``Graph``, ``Node``, ``Edge``).

One model for the API, the blocks layer and the executor. Here only the format is
checked; known blocks, ports, cycles and settings are checked by
``application/blocks/graph.py``.
"""

from typing import Any, Literal

from pydantic import Field, field_validator

from allautimize.core.models.base import BaseModel

__all__ = [
    "DEFAULT_PORT",
    "MAX_NODES",
    "MAX_NOTES",
    "Note",
    "MAX_EDGES",
    "MAX_NODE_TITLE",
    "NodeUI",
    "Node",
    "Edge",
    "Graph",
]

#: str: Port of a block with one output.
DEFAULT_PORT = "default"
#: int: Most nodes in one schema.
MAX_NODES = 200
#: int: Most edges in one schema.
MAX_EDGES = 1000
#: str: Format of a node id: it is used in templates ``{{ n1.text }}``.
NODE_ID_PATTERN = r"^[A-Za-z0-9_-]+$"
#: int: Longest name of a node given by the user.
MAX_NODE_TITLE = 100


class NodeUI(BaseModel):
    """Position of a node on the canvas."""

    x: float
    y: float


class Node(BaseModel):
    """Node of a schema: a block with its settings."""

    id: str = Field(
        min_length=1,
        max_length=64,
        pattern=NODE_ID_PATTERN,
        description="Уникален в пределах схемы; латиница, цифры, _ и -",
    )
    type: str = Field(min_length=1, max_length=128)
    version: int = Field(ge=1)
    #: Any: settings by ``settings_schema`` of the block, may contain ``{{ }}`` templates.
    settings: dict[str, Any] = Field(default_factory=dict)
    ui: NodeUI
    #: str | None: Name of the node given by the user; only for display, the executor ignores it.
    title: str | None = Field(
        default=None,
        max_length=MAX_NODE_TITLE,
        description="Название блока, которое дал пользователь; пусто — название типа блока",
    )

    @field_validator("title")
    @classmethod
    def _empty_title(cls, value: str | None) -> str | None:
        """An empty name means «no name»: the title of the block is shown."""
        return value or None


#: int: Most notes on one schema.
MAX_NOTES = 100
#: int: Longest text of a note.
MAX_NOTE_TEXT = 2000


class NoteUI(NodeUI):
    """Position and size of a note on the canvas."""

    w: float | None = None
    h: float | None = None


class Note(BaseModel):
    """Sticky note on the canvas: only for the user, the executor never reads it."""

    id: str = Field(min_length=1, max_length=64, pattern=NODE_ID_PATTERN)
    text: str = Field(default="", max_length=MAX_NOTE_TEXT)
    ui: NoteUI


class Edge(BaseModel):
    """Connection from an output (port) of one node to another node."""

    id: str = Field(min_length=1, max_length=64)
    source: str = Field(description="id узла-источника")
    source_port: str = Field(default=DEFAULT_PORT, description="id выхода блока-источника")
    target: str = Field(description="id узла-приёмника")


class Graph(BaseModel):
    """Schema of an automation."""

    schema_version: Literal[1] = 1
    nodes: list[Node] = Field(default_factory=list, max_length=MAX_NODES)
    edges: list[Edge] = Field(default_factory=list, max_length=MAX_EDGES)
    #: list[Note]: Notes on the canvas (contract v0.15); the executor ignores them.
    notes: list[Note] = Field(default_factory=list, max_length=MAX_NOTES)
