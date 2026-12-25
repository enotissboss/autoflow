"""Base model for all models in API server."""

from __future__ import annotations

import typing
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Any, Dict, List, Tuple, TypeVar
from uuid import UUID

import pydantic
from polyfactory.factories.pydantic_factory import ModelFactory
from pydantic import ConfigDict, TypeAdapter, create_model

__all__ = ["BaseModel", "Model", "create_restricted_model"]

Model = TypeVar("Model", bound="BaseModel")
_T = TypeVar("_T")


class BaseModel(pydantic.BaseModel):
    """Base model for all models in API server."""

    model_config = ConfigDict(
        populate_by_name=True,
        use_enum_values=True,
        validate_assignment=True,
        str_strip_whitespace=True,
        coerce_numbers_to_str=True,
    )

    def to_dict(
        self,
        show_secrets: bool = False,
        values: dict[Any, Any] = None,  # type: ignore
        to_json: bool = False,
        **kwargs,
    ) -> dict[Any, Any]:
        """Make a representation model from a class object to Dict object.

        Args:
            show_secrets:
                bool.
                default False.
                Shows secret in dict an object if True.
            values:
                Using an object to write to a Dict object.
                default None.
            to_json:
                bool.
                default False.
                If True, then the dict object will be converted to a json object.
            **kwargs:
                Optional arguments to be passed to the Dict object.

        Raises:
            TypeError: If ``values`` are not a Dict object.

        Returns:
            Dict object with reveal password filed.
        """

        values = self.model_dump(**kwargs).items() if not values else values.items()
        r = {}
        for k, v in values:
            v = self.__cast_values(v=v, show_secrets=show_secrets, to_json=to_json)
            r[k] = v
        return r

    def __cast_values(self, v: _T, show_secrets: bool, to_json: bool, **kwargs) -> _T:
        """Cast value for dict object.

        Args:
            v:
                Any value.
            show_secrets:
                If True, then the secret will be revealed.
            to_json:
                If True, then the dict object will be converted to a json object.

        Warnings:
            This method is not memory optimized.
        """

        if isinstance(v, (List, Tuple)):  # type: ignore
            return [  # type: ignore
                self.__cast_values(
                    v=ve,
                    show_secrets=show_secrets,
                    to_json=to_json,
                    **kwargs,
                )
                for ve in v  # type: ignore
            ]

        elif isinstance(v, (pydantic.SecretBytes, pydantic.SecretStr)):
            return self.__cast_secret(v=v, show_secrets=show_secrets)  # type: ignore

        elif isinstance(v, Dict) and v:
            return self.to_dict(  # type: ignore
                show_secrets=show_secrets,
                to_json=to_json,
                values=v,
                **kwargs,
            )

        elif (isinstance(v, UUID) or isinstance(v, Decimal)) and to_json:
            return str(v)  # type: ignore

        elif isinstance(v, (datetime, date, time)) and to_json:
            return self.__cast_datetime_types(v=v)  # type: ignore

        elif isinstance(v, timedelta) and to_json:
            return v.total_seconds()  # type: ignore

        elif isinstance(v, bytes) and to_json:
            return v.decode()  # type: ignore

        return v  # type: ignore

    @staticmethod
    def __cast_datetime_types(v: _T) -> _T:  # type: ignore
        """Cast datetime types to str.

        Args:
            v: Any value.

        Returns:
            str value of ``v``.
        """

        if isinstance(v, datetime):
            if v.tzinfo is not None:
                return str(v.isoformat())  # type: ignore
            else:
                return v.strftime("%Y-%m-%dT%H:%M:%S.%f")  # type: ignore
        elif isinstance(v, date):
            return v.strftime("%Y-%m-%d")  # type: ignore
        elif isinstance(v, time):
            return v.strftime("%H:%M:%S")  # type: ignore

    @staticmethod
    def __cast_secret(v, show_secrets: bool) -> str:  # type: ignore
        """Cast secret value to str.

        Args:
            v: pydantic.Secret* object.
            show_secrets: bool value. If True, then the secret will be revealed.

        Returns: str value of ``v``.
        """

        if isinstance(v, pydantic.SecretBytes):
            return v.get_secret_value().decode() if show_secrets else str(v)
        elif isinstance(v, pydantic.SecretStr):
            return v.get_secret_value() if show_secrets else str(v)

    def delete_attribute(self, attr: str) -> BaseModel:
        """Delete some attribute field from a model.

        Args:
            attr:
                name of field.

        Returns:
            self object.
        """

        delattr(self, attr)
        return self

    def migrate(
        self,
        model: type[BaseModel],
        match_keys: dict[str, str] | None = None,
        extra_fields: dict[str, typing.Any] | None = None,
    ) -> Model:  # type: ignore
        """Migrate one model to another ignoring missmatch.

        Args:
            model:
                Heir BaseModel object.
            match_keys:
                The keys of this object are the names of the
                fields of the model to which the migration will be made, and the
                values are the names of the fields of the current model.
                Key: name of field in self-model.
                Value: name of field in a target model.
            extra_fields:
                The keys of this object are the names of the
                fields of the model to which the migration will be made, and the
                values are the values of the fields of the current model.

                Key: name of field in a target model.

                Value: value of field in a target model.

        Returns:
            pydantic model parsed from ``model``.
        """

        self_dict_model = self.to_dict(show_secrets=True)

        if not match_keys:
            match_keys = {}
        if not extra_fields:
            extra_fields = {}

        for key, value in match_keys.items():
            self_dict_model[key] = self_dict_model.pop(value)

        for key, value in extra_fields.items():
            self_dict_model[key] = value

        adapter = TypeAdapter(model)

        return adapter.validate_python(self_dict_model)

    @classmethod
    def factory(cls):
        """Create random data for model."""

        class Factory(ModelFactory[cls]):
            __use_defaults__ = False

        return Factory


def create_restricted_model(
    base_model: type[BaseModel], exclude_fields: set[str]
) -> type[BaseModel]:
    fields = {
        name: (field.annotation, field)
        for name, field in base_model.model_fields.items()
        if name not in exclude_fields
    }
    return create_model(f"Restricted{base_model.__name__}", __base__=BaseModel, **fields)
