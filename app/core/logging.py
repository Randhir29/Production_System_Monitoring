"""JSON logs to stdout (agent.md 16.3). Request context travels in context variables."""

import contextvars
import json
import logging
import re
import sys
from datetime import UTC, datetime

REQUEST_ID_PATTERN = re.compile(r"[A-Za-z0-9._-]{1,64}")

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("request_id", default=None)
user_id_var: contextvars.ContextVar[int | None] = contextvars.ContextVar("user_id", default=None)
sap_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar("sap_id", default=None)

# Extra fields a caller may pass with logger.info(..., extra={...}).
EXTRA_FIELDS = ("path", "status", "duration_ms")


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, object] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
            "user_id": user_id_var.get(),
            "sap_id": sap_id_var.get(),
        }
        for name in EXTRA_FIELDS:
            if hasattr(record, name):
                payload[name] = getattr(record, name)
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str) -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level)


def resolve_request_id(supplied: str | None) -> str:
    """Accept the client's id only when it matches the safe pattern; otherwise make a new one."""
    if supplied is not None and REQUEST_ID_PATTERN.fullmatch(supplied):
        return supplied
    import uuid

    return uuid.uuid4().hex
