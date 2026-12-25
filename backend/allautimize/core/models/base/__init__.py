"""Base business models.

All models **must** inherit from them.
"""

# ruff: noqa

from allautimize.core.models.base.enum import BaseEnum  # noqa
from allautimize.core.models.base.exception import BaseAPIException  # noqa
from allautimize.core.models.base.model import BaseModel, Model  # noqa
from allautimize.core.models.base.optional_field import OptionalField  # noqa
