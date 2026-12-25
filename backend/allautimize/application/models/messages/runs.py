"""Tasks to run an automation (exchange ``autoflow.runs``, queue ``runs``)."""

from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = ["RunMessage"]


class RunMessage(BaseModel):
    """Run the queued execution.

    Only the id: the version, the draft snapshot and the trigger payload are in the
    ``executions`` row, so the message is small and safe to publish again.

    Attributes:
        execution_id: Row of ``executions`` in status ``queued``.
        retry_from_node: Reserved: node to continue from after a delayed retry (after MVP, Р15).
        request_id: Id of the API request, for logs.
    """

    execution_id: UUID
    retry_from_node: str | None = None
    request_id: str | None = None
