"""Checks of a schema graph.

- :meth:`GraphValidator.check_structure` — on saving a draft: the format is right, blocks
  are known, edges point to existing nodes and ports. An unfinished schema passes.
- :meth:`GraphValidator.validate_graph` — on publishing and test runs: plus one trigger,
  no cycles, every node is reachable, settings and templates are right.

``loc`` of an issue: ``["nodes", node_id, "settings", field]``, ``["edges", edge_id]``,
``["graph"]`` — the site highlights the node, the edge or the whole schema.
"""

from collections import deque
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from pydantic import ValidationError

from allautimize.application.blocks.base import validation_message
from allautimize.application.blocks.credential_kinds import overlaps
from allautimize.application.blocks.registry import AnyBlock, BlockRegistry
from allautimize.application.blocks.templates import (
    ITEM_REFS,
    TemplateRef,
    find_references,
    has_template,
)
from allautimize.application.models.app.graph import Graph, Node

__all__ = ["GraphIssue", "CredentialRef", "GraphValidator", "MAX_TRIGGERS"]

#: int: Most triggers in one schema (several starts of one automation).
MAX_TRIGGERS = 10


@dataclass(frozen=True)
class GraphIssue:
    """Problem of a graph, in the shape of the contract ``FieldError``."""

    loc: tuple[str | int, ...]
    msg: str
    type: str


@dataclass(frozen=True)
class CredentialRef:
    """Credential used by a node.

    Attributes:
        node_id: Node.
        field: Settings field with the credential id.
        credential_id: Credential.
        credential_type: Type the field needs with the settings of the node (``telegram`` —
            a bot or an account).
    """

    node_id: str
    field: str
    credential_id: UUID
    credential_type: str | None


class GraphValidator:
    """Checks graphs against the registry of blocks."""

    def __init__(self, registry: BlockRegistry) -> None:
        """Init validator.

        Args:
            registry: Known blocks.
        """
        self._registry = registry

    @property
    def registry(self) -> BlockRegistry:
        """Known blocks."""
        return self._registry

    def check_structure(self, graph: Graph) -> list[GraphIssue]:
        """Checks for saving a draft.

        Returns:
            Issues; empty if the graph can be saved.
        """
        issues: list[GraphIssue] = []
        nodes: dict[str, Node] = {}
        for node in graph.nodes:
            if node.id in nodes:
                issues.append(
                    GraphIssue(("nodes", node.id), "Повторяется id узла", "graph.duplicate_node")
                )
                continue
            nodes[node.id] = node
            if self._registry.get(node.type, node.version) is None:
                issues.append(
                    GraphIssue(
                        ("nodes", node.id, "type"),
                        f"Неизвестный блок {node.type} (версия {node.version})",
                        "graph.unknown_block",
                    )
                )

        edge_ids: set[str] = set()
        for edge in graph.edges:
            loc: tuple[str | int, ...] = ("edges", edge.id)
            if edge.id in edge_ids:
                issues.append(GraphIssue(loc, "Повторяется id связи", "graph.duplicate_edge"))
                continue
            edge_ids.add(edge.id)
            if edge.source not in nodes or edge.target not in nodes:
                issues.append(
                    GraphIssue(loc, "Связь ведёт к несуществующему узлу", "graph.unknown_node")
                )
                continue
            if edge.source == edge.target:
                issues.append(
                    GraphIssue(loc, "Узел не может быть связан сам с собой", "graph.self_loop")
                )
                continue
            source = nodes[edge.source]
            block = self._registry.get(source.type, source.version)
            ports = {p.id for p in block.ports_for(source.settings)} if block is not None else set()
            if block is not None and edge.source_port not in ports:
                issues.append(
                    GraphIssue(
                        (*loc, "source_port"),
                        f"У блока «{block.title}» нет выхода {edge.source_port}",
                        "graph.unknown_port",
                    )
                )
        return issues

    def validate_graph(self, graph: Graph) -> list[GraphIssue]:
        """Full check for publishing and test runs.

        Returns:
            Issues; empty if the graph can be run.
        """
        issues = self.check_structure(graph)
        if issues:
            return issues

        nodes = {node.id: node for node in graph.nodes}
        triggers = [
            node for node in graph.nodes if self._registry.is_trigger(node.type, node.version)
        ]
        count_issue = self._trigger_count_issue(len(triggers))
        if count_issue is not None:
            return [count_issue]
        trigger_ids = {trigger.id for trigger in triggers}
        issues += [
            GraphIssue(
                ("edges", edge.id), "В триггер не может входить связь", "graph.trigger_input"
            )
            for edge in graph.edges
            if edge.target in trigger_ids
        ]

        parents: dict[str, set[str]] = {node_id: set() for node_id in nodes}
        children: dict[str, set[str]] = {node_id: set() for node_id in nodes}
        for edge in graph.edges:
            parents[edge.target].add(edge.source)
            children[edge.source].add(edge.target)

        cycle = self._cycle_nodes(parents, children)
        if cycle:
            names = ", ".join(sorted(nodes[node_id].title or node_id for node_id in cycle))
            return [*issues, GraphIssue(("graph",), f"Схема содержит цикл: {names}", "graph.cycle")]

        reached_by = self._reached_by(triggers, nodes, children)
        for node in graph.nodes:
            if not reached_by[node.id]:
                issues.append(
                    GraphIssue(
                        ("nodes", node.id), "Узел не связан с триггером", "graph.unreachable"
                    )
                )
            block = self._registry.get(node.type, node.version)
            if block is None:  # checked by check_structure
                continue
            issues += self._settings_issues(node, block)
            ancestors = self._descendants(node.id, parents)
            issues += self._template_issues(node, nodes, ancestors, reached_by)
        issues += self._requirement_issues(graph)
        return issues

    @staticmethod
    def _trigger_count_issue(count: int) -> GraphIssue | None:
        """No trigger or too many: the rest of the checks make no sense then."""
        if count == 0:
            return GraphIssue(
                ("graph",),
                "В схеме нет триггера: добавьте блок, с которого она начинается",
                "graph.trigger_count",
            )
        if count > MAX_TRIGGERS:
            return GraphIssue(
                ("graph",), f"Триггеров не больше {MAX_TRIGGERS}", "graph.trigger_count"
            )
        return None

    def _reached_by(
        self, triggers: list[Node], nodes: dict[str, Node], children: dict[str, set[str]]
    ) -> dict[str, set[str]]:
        """Which triggers lead a run to each node."""
        reached_by: dict[str, set[str]] = {node_id: set() for node_id in nodes}
        for trigger in triggers:
            for node_id in self._descendants(trigger.id, children) | {trigger.id}:
                reached_by[node_id].add(trigger.id)
        return reached_by

    def _requirement_issues(self, graph: Graph) -> list[GraphIssue]:
        """Nodes that need a credential type somewhere else in the schema (a bot for a photo)."""
        present = {ref.credential_type for ref in self.credential_refs(graph)}
        issues: list[GraphIssue] = []
        for node in graph.nodes:
            block = self._registry.get(node.type, node.version)
            needed = block.schema_requirement(node.settings) if block is not None else None
            if needed is not None and not any(
                p is not None and overlaps(p, needed[0]) for p in present
            ):
                issues.append(GraphIssue(("nodes", node.id), needed[1], "graph.requirement"))
        return issues

    def find_trigger(
        self, graph: Graph, node_id: str | None = None
    ) -> tuple[Node, AnyBlock] | None:
        """A trigger node of a valid graph and its block: ``node_id``, or the first one."""
        for node, block in self.find_triggers(graph):
            if node_id is None or node.id == node_id:
                return node, block
        return None

    def find_triggers(self, graph: Graph) -> list[tuple[Node, AnyBlock]]:
        """All trigger nodes of the graph (in its order) with their blocks."""
        found: list[tuple[Node, AnyBlock]] = []
        for node in graph.nodes:
            block = self._registry.get(node.type, node.version)
            if block is not None and self._registry.is_trigger(node.type, node.version):
                found.append((node, block))
        return found

    def credential_refs(self, graph: Graph) -> list[CredentialRef]:
        """Credentials used by the nodes; ids that are not UUIDs are skipped (a settings issue)."""
        refs: list[CredentialRef] = []
        for node in graph.nodes:
            block = self._registry.get(node.type, node.version)
            if block is None:
                continue
            for field in block.credential_field_types():
                try:
                    credential_id = UUID(str(node.settings.get(field)))
                except ValueError:
                    continue  # empty optional field, or not a UUID (a settings issue)
                credential_type = block.credential_type_for(field, node.settings)
                refs.append(CredentialRef(node.id, field, credential_id, credential_type))
        return refs

    @staticmethod
    def _cycle_nodes(parents: dict[str, set[str]], children: dict[str, set[str]]) -> set[str]:
        """Nodes left after removing nodes without inputs again and again (Kahn)."""
        in_degree = {node_id: len(sources) for node_id, sources in parents.items()}
        ready = deque(node_id for node_id, degree in in_degree.items() if degree == 0)
        while ready:
            node_id = ready.popleft()
            for child in children[node_id]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    ready.append(child)
        return {node_id for node_id, degree in in_degree.items() if degree > 0}

    @staticmethod
    def _descendants(start: str, links: dict[str, set[str]]) -> set[str]:
        """Nodes reachable from ``start`` by ``links`` (children or parents), without it."""
        seen: set[str] = set()
        stack = list(links[start])
        while stack:
            node_id = stack.pop()
            if node_id not in seen:
                seen.add(node_id)
                stack.extend(links[node_id])
        return seen

    @staticmethod
    def _settings_issues(node: Node, block: AnyBlock) -> list[GraphIssue]:
        """Settings by the ``Settings`` model of the block.

        A field with a template is checked only at run time: its value is not known yet.
        """
        try:
            block.Settings.model_validate(node.settings)
        except ValidationError as error:
            return [
                GraphIssue(
                    ("nodes", node.id, "settings", *item["loc"]),
                    validation_message(item),
                    item["type"],
                )
                for item in error.errors()
                if not has_template(item.get("input"))
            ]
        return []

    def _template_issues(
        self,
        node: Node,
        nodes: dict[str, Node],
        ancestors: set[str],
        reached_by: dict[str, set[str]] | None = None,
    ) -> list[GraphIssue]:
        """Templates refer to fields of nodes that run before this one.

        With several triggers the source must run on every start that reaches this node:
        the same triggers lead to both, otherwise its data is missing in some runs.
        """
        issues: list[GraphIssue] = []
        block = self._registry.get(node.type, node.version)
        item_fields = block.item_template_fields if block is not None else frozenset()
        for field, value in node.settings.items():
            loc: tuple[str | int, ...] = ("nodes", node.id, "settings", field)
            for ref in find_references(value):
                source = nodes.get(ref.node_id)
                if ref.node_id in ITEM_REFS and source is None:
                    if field not in item_fields:
                        issues.append(
                            GraphIssue(
                                loc,
                                f"{{{{ {ref} }}}} — элемент списка: он есть только в блоках "
                                "«… по списку» («Текст по списку», «HTTP-запрос по списку»…)",
                                "template.item_outside_list",
                            )
                        )
                elif source is None:
                    issues.append(
                        GraphIssue(loc, f"Нет узла {ref.node_id}", "template.unknown_node")
                    )
                elif ref.node_id not in ancestors:
                    issues.append(
                        GraphIssue(
                            loc,
                            f"Данные узла {ref.node_id} недоступны: он выполняется не раньше этого",
                            "template.not_upstream",
                        )
                    )
                elif reached_by is not None and (
                    other := reached_by[node.id] - reached_by[ref.node_id]
                ):
                    names = ", ".join(sorted(f"«{self._title(nodes[t])}»" for t in other))
                    issues.append(
                        GraphIssue(
                            loc,
                            f"Данных узла {ref.node_id} нет при запуске от триггера {names}",
                            "template.other_trigger",
                        )
                    )
                elif (missing := self._missing_field(source, ref)) is not None:
                    issues.append(GraphIssue(loc, missing, "template.unknown_field"))
        return issues

    def _title(self, node: Node) -> str:
        """Name of a node for messages: its own title or the title of its block."""
        block = self._registry.get(node.type, node.version)
        return node.title or (block.title if block is not None else node.id)

    def _missing_field(self, source: Node, ref: TemplateRef) -> str | None:
        """Text of the issue if the path is not in the output schema of the source block."""
        block = self._registry.get(source.type, source.version)
        if block is None:
            return None
        current: dict[str, Any] = block.output_schema()
        for part in ref.path:
            if current.get("type") == "array" and part.isdigit():
                current = current.get("items", {})
                continue
            properties: dict[str, Any] | None = current.get("properties")
            if properties is None:
                return None  # free object: cannot be checked before the run
            if part not in properties:
                return f"У блока «{block.title}» нет поля {ref}"
            current = properties[part]
        return None
