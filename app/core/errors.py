"""Error envelope (agent.md 14.2). One exception type; the code and HTTP status travel with it."""

from typing import Any


class AppError(Exception):
    def __init__(self, http_status: int, code: str, message: str, details: dict[str, Any] | None = None):
        super().__init__(message)
        self.http_status = http_status
        self.code = code
        self.message = message
        self.details = details or {}


def invalid_credentials() -> AppError:
    return AppError(401, "INVALID_CREDENTIALS", "Invalid ADS ID or password")


def unauthenticated(message: str = "Authentication required") -> AppError:
    return AppError(401, "UNAUTHENTICATED", message)


def session_expired() -> AppError:
    return AppError(401, "SESSION_EXPIRED", "Session expired, log in again")


def forbidden(message: str = "You are not allowed to do this") -> AppError:
    return AppError(403, "FORBIDDEN", message)


def not_found(message: str = "Not found") -> AppError:
    return AppError(404, "NOT_FOUND", message)


def plant_not_found() -> AppError:
    return AppError(404, "PLANT_NOT_FOUND", "Plant not found")


def conflict(message: str, code: str = "CONFLICT") -> AppError:
    return AppError(409, code, message)


def validation_error(message: str, details: dict[str, Any] | None = None) -> AppError:
    return AppError(422, "VALIDATION_ERROR", message, details)


def date_range_too_large(max_days: int) -> AppError:
    return AppError(422, "DATE_RANGE_TOO_LARGE", "Date range is too large", {"max_days": max_days})


def too_many_attempts() -> AppError:
    return AppError(429, "TOO_MANY_ATTEMPTS", "Too many attempts, try again later")


def service_busy() -> AppError:
    return AppError(503, "SERVICE_BUSY", "Service busy, try again")


def auth_service_unavailable() -> AppError:
    return AppError(503, "AUTH_SERVICE_UNAVAILABLE", "Authentication service unavailable")
