"""Name of a node (``Node.title``, contract v0.10): optional, only for display.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import unittest

from pydantic import ValidationError

from allautimize.application.models.app.graph import MAX_NODE_TITLE, Graph, Node

_NODE = {"id": "n1", "type": "telegram.message_received", "version": 2, "ui": {"x": 0, "y": 0}}


class NodeTitleTest(unittest.TestCase):
    def test_old_schemas_have_no_title(self) -> None:
        node = Node.model_validate(_NODE)
        self.assertIsNone(node.title)

    def test_title_is_kept_and_trimmed(self) -> None:
        node = Node.model_validate({**_NODE, "title": "  Заявки из чата  "})
        self.assertEqual(node.title, "Заявки из чата")
        dumped = Graph(schema_version=1, nodes=[node], edges=[]).model_dump(mode="json")
        self.assertEqual(dumped["nodes"][0]["title"], "Заявки из чата")

    def test_empty_title_means_no_title(self) -> None:
        for value in ("", "   ", None):
            self.assertIsNone(Node.model_validate({**_NODE, "title": value}).title)

    def test_too_long_title_is_rejected(self) -> None:
        with self.assertRaises(ValidationError):
            Node.model_validate({**_NODE, "title": "я" * (MAX_NODE_TITLE + 1)})


if __name__ == "__main__":
    unittest.main()
