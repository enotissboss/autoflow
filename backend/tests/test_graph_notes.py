"""Notes on the canvas (contract v0.15): optional ``Graph.notes``, the executor ignores them.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import unittest

from pydantic import ValidationError

from allautimize.application.models.app.graph import MAX_NOTES, Graph

_NODE = {"id": "n1", "type": "schedule.daily", "version": 2, "ui": {"x": 0, "y": 0}}


class GraphNotesTest(unittest.TestCase):
    def test_old_graph_without_notes(self) -> None:
        self.assertEqual(Graph.model_validate({"nodes": [_NODE], "edges": []}).notes, [])

    def test_note_with_size(self) -> None:
        note = {"id": "note1", "text": "Привет", "ui": {"x": 1, "y": 2, "w": 240}}
        graph = Graph.model_validate({"nodes": [_NODE], "edges": [], "notes": [note]})
        self.assertEqual(graph.notes[0].ui.w, 240)
        self.assertIsNone(graph.notes[0].ui.h)

    def test_limits(self) -> None:
        long_note = {"id": "note1", "text": "x" * 2001, "ui": {"x": 0, "y": 0}}
        with self.assertRaises(ValidationError):
            Graph.model_validate({"notes": [long_note]})
        many = [{"id": f"m{i}", "ui": {"x": 0, "y": 0}} for i in range(MAX_NOTES + 1)]
        with self.assertRaises(ValidationError):
            Graph.model_validate({"notes": many})


if __name__ == "__main__":
    unittest.main()
