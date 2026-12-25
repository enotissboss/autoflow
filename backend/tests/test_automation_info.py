"""Name and description of an automation (contract v0.11): trimmed, name not empty, description ≤ 500.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import unittest

from pydantic import ValidationError

from allautimize.application.models.api.automations import AutomationCreate, AutomationUpdate


class AutomationInfoTest(unittest.TestCase):
    def test_spaces_are_trimmed(self) -> None:
        body = AutomationUpdate.model_validate({"name": "  Заявки ", "description": " с сайта  "})
        self.assertEqual(body.name, "Заявки")
        self.assertEqual(body.description, "с сайта")

    def test_name_of_spaces_is_rejected(self) -> None:
        for model in (AutomationCreate, AutomationUpdate):
            with self.subTest(model=model.__name__), self.assertRaises(ValidationError):
                model.model_validate({"name": "   "})

    def test_description_up_to_500(self) -> None:
        AutomationUpdate.model_validate({"description": "x" * 500})
        with self.assertRaises(ValidationError):
            AutomationUpdate.model_validate({"description": "x" * 501})

    def test_missing_fields_are_kept(self) -> None:
        body = AutomationUpdate.model_validate({})
        self.assertIsNone(body.name)
        self.assertIsNone(body.description)
        self.assertEqual(AutomationCreate.model_validate({"name": "A"}).description, "")


if __name__ == "__main__":
    unittest.main()
