"""Draft graph of a group automation as a Yjs document (pycrdt) and back.

The layout is the same on the site (``frontend/src/features/collab/ydoc.ts``):

- ``nodes``: id → Map ``{type, version, title, x, y, settings: Map}``; a text value of a setting
  is ``Text`` (merged by characters), any other value is JSON;
- ``edges``: id → JSON ``{source, source_port, target}``;
- ``notes``: id → Map ``{text: Text, x, y, w, h}``.

Each block, edge and note is its own key: two people changing different blocks never conflict.
"""

from typing import Any

import pycrdt as Y

__all__ = ["graph_to_doc", "doc_to_graph", "plain"]


def plain(value: Any) -> Any:
    """JSON from Yjs: whole floats back to int (Yjs keeps numbers as float)."""
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    if isinstance(value, list):
        return [plain(v) for v in value]
    return value


def _setting(value: Any) -> Any:
    return Y.Text(value) if isinstance(value, str) else value


def graph_to_doc(graph: dict[str, Any]) -> Y.Doc:
    """A new document with the graph (the first person who opens the schema builds it)."""
    doc: Y.Doc = Y.Doc()
    nodes = doc.get("nodes", type=Y.Map)
    edges = doc.get("edges", type=Y.Map)
    notes = doc.get("notes", type=Y.Map)
    with doc.transaction():
        for node in graph.get("nodes") or []:
            ui = node.get("ui") or {}
            nodes[node["id"]] = Y.Map(
                {
                    "type": node["type"],
                    "version": node.get("version", 1),
                    "title": node.get("title"),
                    "x": ui.get("x", 0),
                    "y": ui.get("y", 0),
                    "settings": Y.Map(
                        {k: _setting(v) for k, v in (node.get("settings") or {}).items()}
                    ),
                }
            )
        for edge in graph.get("edges") or []:
            edges[edge["id"]] = {
                "source": edge["source"],
                "source_port": edge.get("source_port") or "out",
                "target": edge["target"],
            }
        for note in graph.get("notes") or []:
            ui = note.get("ui") or {}
            notes[note["id"]] = Y.Map(
                {
                    "text": Y.Text(note.get("text") or ""),
                    "x": ui.get("x", 0),
                    "y": ui.get("y", 0),
                    "w": ui.get("w"),
                    "h": ui.get("h"),
                }
            )
    return doc


def _value(value: Any) -> Any:
    if isinstance(value, Y.Text):
        return str(value)
    if isinstance(value, (Y.Map, Y.Array)):
        return plain(value.to_py())
    return plain(value)


def _nodes(doc: Y.Doc) -> list[dict[str, Any]]:
    nodes_map = doc.get("nodes", type=Y.Map)
    nodes: list[dict[str, Any]] = []
    for node_id in sorted(nodes_map.keys()):
        item = nodes_map[node_id]
        if not isinstance(item, Y.Map):
            continue
        settings = item.get("settings")
        node: dict[str, Any] = {
            "id": node_id,
            "type": str(item.get("type", "")),
            "version": plain(item.get("version", 1)),
            "ui": {"x": float(item.get("x") or 0), "y": float(item.get("y") or 0)},
            "settings": (
                {k: _value(settings[k]) for k in settings.keys()}
                if isinstance(settings, Y.Map)
                else {}
            ),
        }
        if item.get("title"):
            node["title"] = str(item["title"])
        nodes.append(node)
    return nodes


def _edges(doc: Y.Doc, ids: set[str]) -> list[dict[str, Any]]:
    edges = []
    edges_map = doc.get("edges", type=Y.Map)
    for edge_id in sorted(edges_map.keys()):
        edge = plain(edges_map[edge_id])
        if isinstance(edge, dict) and edge.get("source") in ids and edge.get("target") in ids:
            edges.append({"id": edge_id, **edge})
    return edges


def _notes(doc: Y.Doc) -> list[dict[str, Any]]:
    notes = []
    notes_map = doc.get("notes", type=Y.Map)
    for note_id in sorted(notes_map.keys()):
        item = notes_map[note_id]
        if not isinstance(item, Y.Map):
            continue
        ui: dict[str, Any] = {"x": float(item.get("x") or 0), "y": float(item.get("y") or 0)}
        for key in ("w", "h"):
            if item.get(key) is not None:
                ui[key] = float(item[key])
        notes.append({"id": note_id, "text": _value(item.get("text", "")), "ui": ui})
    return notes


def doc_to_graph(doc: Y.Doc) -> dict[str, Any]:
    """The draft graph from the document.

    An edge to a block deleted by somebody else at the same time is dropped: the merged
    document may have it, a saved draft must not.
    """
    nodes = _nodes(doc)
    graph: dict[str, Any] = {
        "schema_version": 1,
        "nodes": nodes,
        "edges": _edges(doc, {n["id"] for n in nodes}),
    }
    notes = _notes(doc)
    if notes:
        graph["notes"] = notes
    return graph
