"""One error type, worded so that an agent can act on it."""

from typing import Any


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, details: Any = None) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message
        self.details = details


def invalid(message: str, code: str = "invalid") -> ApiError:
    return ApiError(422, code, message)


def not_found(what: str) -> ApiError:
    return ApiError(404, "not_found", f"There is no {what}.")
