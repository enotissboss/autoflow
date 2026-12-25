"""Конструктор «Jira: найти карточки» v2: фильтры → JQL, экранирование, настройки, списки.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import json
import sys
import types
import unittest
import uuid
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.jira import api  # noqa: E402
from allautimize.application.blocks.jira.blocks import SearchV2Settings  # noqa: E402
from allautimize.application.blocks.jira.jql import build_jql, quote  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402

_CASES = Path(__file__).resolve().parents[2] / "frontend" / "docs" / "jql-cases.json"


class BuildJqlTest(unittest.TestCase):
    @unittest.skipUnless(_CASES.exists(), "нет фронта рядом (сборка бэкенда отдельно)")
    def test_shared_cases(self) -> None:
        # Те же примеры проверяет предпросмотр на сайте: запрос на сайте = запрос при запуске.
        for case in json.loads(_CASES.read_text(encoding="utf-8"))["cases"]:
            with self.subTest(case["name"]):
                self.assertEqual(build_jql(case["settings"]), case["jql"])

    def test_quote_escapes(self) -> None:
        self.assertEqual(quote('a"b\\c'), '"a\\"b\\\\c"')

    def test_wrong_date_and_field(self) -> None:
        with self.assertRaisesRegex(ValueError, "ГГГГ-ММ-ДД"):
            build_jql({"project": "P", "created": "range", "created_from": "01.10.2026"})
        with self.assertRaisesRegex(ValueError, "не id поля"):
            build_jql({"project": "P", "conditions": [{"field": "a b) OR (x", "value": "1"}]})


class SearchV2SettingsTest(unittest.TestCase):
    base = {"credential_id": str(uuid.uuid4())}

    def test_builder_needs_project(self) -> None:
        with self.assertRaisesRegex(ValueError, "Выберите проект"):
            SearchV2Settings.model_validate(self.base)
        settings = SearchV2Settings.model_validate({**self.base, "project": " PSD "})
        self.assertEqual(settings.query(), 'project = "PSD" ORDER BY created DESC')

    def test_own_jql_needs_text_and_is_used_as_is(self) -> None:
        with self.assertRaisesRegex(ValueError, "Впишите запрос JQL"):
            SearchV2Settings.model_validate({**self.base, "mode": "jql"})
        own = SearchV2Settings.model_validate({**self.base, "mode": "jql", "jql": "key = A-1"})
        self.assertEqual(own.query(), "key = A-1")

    def test_wrong_date_after_templates_is_fatal(self) -> None:
        settings = SearchV2Settings.model_validate(
            {**self.base, "project": "PSD", "created": "range", "created_from": "вчера"}
        )
        with self.assertRaisesRegex(FatalError, "ГГГГ-ММ-ДД"):
            settings.query()

    def test_unknown_choice(self) -> None:
        with self.assertRaises(ValueError):
            SearchV2Settings.model_validate({**self.base, "project": "P", "order": "key; DROP"})

    def test_registry_keeps_v1_and_marks_filters(self) -> None:
        registry = default_registry()
        self.assertIsNotNone(registry.get("jira.search", 1))
        v2 = registry.get("jira.search", 2)
        assert v2 is not None
        props = v2.settings_schema()["properties"]
        self.assertEqual(props["project"]["x-options"], {"kind": "jira.projects"})
        self.assertEqual(props["jql"]["x-show-if"], {"mode": "jql"})
        self.assertTrue(props["assignee"]["x-advanced"])
        self.assertNotIn("x-advanced", props["created"])


class _Http:
    """Answers of Jira by path; remembers the paths asked."""

    def __init__(self, answers: dict[str, Any]) -> None:
        self.answers = answers
        self.paths: list[str] = []

    async def request(self, method: str, url: str, **_: Any) -> Any:
        path = url.split("example.atlassian.net", 1)[1]
        self.paths.append(path)
        reply = MagicMock()
        reply.status = 200
        reply.text = json.dumps(self.answers[path])
        reply.content = reply.text.encode()
        reply.headers = {"content-type": "application/json"}
        reply.json = lambda: self.answers[path]
        return reply


class JiraOptionsTest(unittest.TestCase):
    data = {"url": "https://example.atlassian.net", "token": "t", "email": "a@b.c"}

    def run_options(self, http: _Http, kind: str, parent: str = "") -> list[dict[str, str]]:
        return asyncio.run(api.options(http, self.data, kind, parent))  # type: ignore[arg-type]

    def test_statuses_of_project_are_unique(self) -> None:
        http = _Http(
            {
                "/rest/api/2/project/PSD/statuses": [
                    {"statuses": [{"name": "Открыта"}, {"name": "Готово"}]},
                    {"statuses": [{"name": "Открыта"}]},
                ]
            }
        )
        found = self.run_options(http, "jira.statuses", "PSD")
        self.assertEqual([o["value"] for o in found], ["Открыта", "Готово"])

    def test_parent_not_a_key_does_not_go_into_the_path(self) -> None:
        http = _Http({"/rest/api/2/status": [{"name": "Открыта"}]})
        self.run_options(http, "jira.statuses", "../../myself")
        self.assertEqual(http.paths, ["/rest/api/2/status"])

    def test_projects(self) -> None:
        http = _Http({"/rest/api/2/project": [{"key": "PSD", "name": "Поддержка"}]})
        self.assertEqual(
            self.run_options(http, "jira.projects"), [{"value": "PSD", "label": "PSD — Поддержка"}]
        )


if __name__ == "__main__":
    unittest.main()
