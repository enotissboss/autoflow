"""Base redis repository."""

import datetime
import json
import re
import typing
from abc import ABC
from typing import Optional

from redis.asyncio import Redis  # type: ignore[import-untyped]
from redis.commands.search.query import Query  # type: ignore[import-untyped]
from redis.commands.search.result import Result  # type: ignore[import-untyped]

from allautimize.core.logger import get_logger


class BaseRedisRepository(ABC):
    """Repository for Redis operations."""

    def __init__(self, redis_session: Redis):
        self.redis = redis_session
        self.__logger = get_logger(__name__)

    async def query_builder(self, query) -> Query:  # noqa
        """Build redis query."""

        excluded_fields = {"message_created_at_from", "chat_telegram_id"}

        def _escape_value(value: typing.Union[str, int, float]) -> str:
            """Escapes special characters in values for RediSearch."""
            return re.sub(r'([{}[\]"\'!@#$%^&*()\-+=~|\\/:;.,])', r"\\\1", str(value))

        def _process_filter_values(process_values: typing.Union[str, list]) -> str:
            """Processes and escapes filter values."""
            if isinstance(process_values, list):
                return "|".join(_escape_value(value) for value in process_values)
            return _escape_value(process_values)

        def _should_exclude_key(filter_key: str, excluded: set) -> bool:
            """Determines if a key should be excluded from filtering."""
            key_str = str(filter_key)
            return any(excluded_part in key_str for excluded_part in excluded)

        def _build_date_range_query(
            field_name: str,
            from_time: Optional[datetime.datetime] = None,
            to_time: Optional[datetime.datetime] = None,
        ) -> str:
            """Builds a RediSearch date range query for timestamp fields."""
            start = "-inf" if from_time is None else int(from_time.timestamp())
            end = (
                "+inf"
                if to_time is None
                else int(
                    datetime.datetime.combine(to_time, datetime.datetime.max.time()).timestamp()
                )
            )
            return f"@{field_name}:[{start} {end}]"

        def _build_datetime_filters(
            field_name,
            date_from: datetime.datetime | None = None,
            date_to: datetime.datetime | None = None,
        ) -> list[str]:
            """Builds datetime filters from query parameters."""
            datetime_fields = [
                (field_name, date_from, date_to),
            ]
            return [
                _build_date_range_query(field, start, end)
                for field, start, end in datetime_fields
                if start is not None or end is not None
            ]

        base_filter = ""

        # Add other filters
        for key, values in query.to_dict().items():
            if _should_exclude_key(key, excluded_fields):
                continue
            if values:
                processed_values = _process_filter_values(values)

                filter_key = key
                if isinstance(values, list):
                    filter_key = key[:-1]

                base_filter += f" @{filter_key}:{{{processed_values}}}"

        base_filter = base_filter.strip()

        self.__logger.info("Redis FT query: %s", base_filter)

        return Query(base_filter)

    @staticmethod
    async def convert_redis_result(result: Result, model):
        """
        Convert Redis Search results to model.

        Args:
            result: Return value from redis.ft().search()
            model: Pydantic model to validate

        Returns:
            model
        """
        list_data = []
        convert_model = model

        if typing.get_origin(model) is list:
            convert_model = typing.get_args(model)[0]

        for doc in result.docs:
            # Create a dictionary from the document
            doc_data = {
                "id": doc.id,
                **{
                    k: v.decode("utf-8") if isinstance(v, bytes) else v
                    for k, v in doc.__dict__.items()
                    if not k.startswith("_")
                },
            }

            # Handle JSON fields if they exist
            if "json" in doc_data:
                try:
                    # If the entire document is stored as JSON
                    json_data = json.loads(doc_data["json"])
                    data = convert_model.model_validate(json_data)
                except json.JSONDecodeError:
                    # Fallback to regular processing
                    data = convert_model.model_validate(doc_data)
            else:
                data = convert_model.model_validate(doc_data)

            if not typing.get_origin(model) is list:
                return data

            list_data.append(data)

        return list_data

    async def create(
        self,
        redis_key: str,
        redis_value: str,
        expire_time: Optional[int] = None,
    ):
        """Create or update key-value pair in Redis."""
        await self.redis.execute_command("JSON.SET", redis_key, ".", redis_value)
        if expire_time:
            await self.redis.expire(redis_key, expire_time)

    async def read(
        self,
        redis_key: str,
        model,
    ):
        """Read value by key from Redis."""
        results = await self.redis.execute_command("JSON.GET", redis_key)

        if results:
            data = json.loads(results)

            if typing.get_origin(model) is list:
                model = typing.get_args(model)[0]
                return [model(**item) for item in data]

            return model(**data)

    async def delete(self, redis_key: str):
        """Delete from Redis."""
        await self.redis.execute_command("JSON.DEL", redis_key)

    async def append_list(
        self,
        redis_key: str,
        redis_value: str,
    ):
        """Append value to redis list."""
        await self.redis.execute_command("JSON.ARRAPPEND", redis_key, ".", redis_value)

    async def read_ft(
        self, query, index: str, model, limit: int | None = None, sort_by: str | None = None
    ):
        """Read full text Redis."""

        redis_query = await self.query_builder(query)

        if sort_by:
            redis_query = redis_query.sort_by(sort_by, asc=False)
        if limit:
            redis_query = redis_query.paging(0, limit)

        result: Result = await self.redis.ft(index).search(redis_query)  # type: ignore

        return await self.convert_redis_result(result, model)

    async def create_many(self, items):
        """Create many."""
        pipe = await self.redis.pipeline()
        for key, value in items.items():
            pipe.execute_command("JSON.SET", key, ".", value)

        await pipe.execute()
