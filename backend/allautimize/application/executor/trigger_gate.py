"""Check of the conditions right after a trigger, before a run is created (ТЗ «блоки», этап Б).

After the trigger «Сообщение в Telegram» was split, every message starts the schema and most
runs stop at the first condition. When the trigger is followed only by pure conditions
(:class:`PureCondition`: no services, no network), they are checked here on the trigger output:
if every path ends in an output without connections, no run is created and no limit is spent.
Any doubt (an error, a block that is not a pure condition) means «create the run».
"""

from collections.abc import Mapping
from typing import Any

from allautimize.application.blocks.base import BlockError
from allautimize.application.blocks.conditions.base import PureCondition
from allautimize.application.blocks.registry import BlockRegistry
from allautimize.application.blocks.templates import render
from allautimize.application.models.app.graph import Graph, Node

__all__ = ["TriggerGate"]


class TriggerGate:
    """Decides whether a trigger event leads anywhere."""

    def __init__(self, graph: Graph, trigger_id: str, registry: BlockRegistry) -> None:
        """Init.

        Args:
            graph: Schema of the active version.
            trigger_id: Id of the trigger node.
            registry: Known blocks.
        """
        self._trigger_id = trigger_id
        self._nodes: dict[str, Node] = {node.id: node for node in graph.nodes}
        self._registry = registry
        self._links: dict[tuple[str, str], list[str]] = {}
        self._children: dict[str, list[str]] = {}
        for edge in graph.edges:
            self._links.setdefault((edge.source, edge.source_port), []).append(edge.target)
            self._children.setdefault(edge.source, []).append(edge.target)

    @classmethod
    def build(cls, graph: Graph, trigger_id: str, registry: BlockRegistry) -> "TriggerGate | None":
        """A gate only if the trigger is followed by pure conditions alone."""
        gate = cls(graph, trigger_id, registry)
        children = gate._children.get(trigger_id, [])
        if not children or not all(gate._pure(child) for child in children):
            return None
        return gate

    def passes(self, trigger_output: Mapping[str, Any]) -> bool:
        """Whether at least one path from the trigger goes on (so a run must be created)."""
        outputs: dict[str, Any] = {self._trigger_id: dict(trigger_output)}
        return any(
            self._alive(child, outputs) for child in self._children.get(self._trigger_id, [])
        )

    def _pure(self, node_id: str) -> PureCondition[Any, Any] | None:
        node = self._nodes.get(node_id)
        block = node and self._registry.get(node.type, node.version)
        return block if isinstance(block, PureCondition) else None

    def _alive(self, node_id: str, outputs: dict[str, Any]) -> bool:
        """The path through the node does some work (a block that is not a pure condition)."""
        block = self._pure(node_id)
        if block is None:
            return True
        try:
            settings = block.parse_settings(render(self._nodes[node_id].settings, outputs))
            result = block.decide(settings)
        except (BlockError, KeyError, TypeError, ValueError):
            return True  # the run itself shows the error to the user
        outputs = {**outputs, node_id: result.output.model_dump(mode="json", by_alias=True)}
        return any(
            self._alive(child, outputs) for child in self._links.get((node_id, result.port), [])
        )
