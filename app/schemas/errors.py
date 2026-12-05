"""Error envelope of the v1 API (agent.md §7.6), for the OpenAPI documentation."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    """The ``error`` object: a stable machine code, a safe message and optional details."""

    code: str = Field(description="Stable error code, for example SERVICE_BUSY.", examples=["SERVICE_BUSY"])
    message: str = Field(description="Human-readable message; never contains SQL, DSNs or stack traces.")
    details: dict[str, Any] = Field(default_factory=dict, description="Extra context such as the plant.")


class ErrorEnvelope(BaseModel):
    """Body of every v1 error response (§7.6)."""

    status: Literal["failure"] = "failure"
    error: ErrorBody
    request_id: str = Field(description="Echo of the X-Request-ID response header.")


SERVICE_BUSY_RESPONSES: dict[int | str, dict[str, Any]] = {
    503: {
        "model": ErrorEnvelope,
        "description": (
            "SERVICE_BUSY: a database connection pool had no free connection in time. "
            "Retry after the number of seconds in the Retry-After header."
        ),
    }
}
