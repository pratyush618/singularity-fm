"""Common error handling module."""

from typing import TYPE_CHECKING, Any, Dict, Optional

from fastapi import HTTPException
from pydantic import ValidationError

from .logger import log

if TYPE_CHECKING:
    from pymongo.errors import PyMongoError
    from sqlalchemy.exc import SQLAlchemyError


class BaseCustomError(Exception):
    """Base class for all custom errors."""

    def __init__(self, message: str, error_code: str, status_code: int = 500, details: Optional[Dict[str, Any]] = None):
        self.message = message
        self.error_code = error_code
        self.status_code = status_code
        self.details = details or {}
        log.error(message, error_code=error_code, status_code=status_code, details=self.details)
        super().__init__(self.message)

    @property
    def hint(self) -> str:
        return ""


class DatabaseError(BaseCustomError):
    """Database related errors."""

    def __init__(self, message: str, original_error: Optional["SQLAlchemyError"] = None, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="DATABASE_ERROR",
            status_code=500,
            details={"original_error": str(original_error) if original_error else None, **(details or {})},
        )

    @property
    def hint(self) -> str:
        return (
            "1. Check your database connection string in settings\n"
            "2. Ensure the database server is running\n"
            "3. Check that migrations are up to date: scripts startup"
        )


class MongoError(BaseCustomError):
    """MongoDB related errors."""

    def __init__(
        self,
        message: str,
        original_error: Optional["PyMongoError"] = None,
        details: Optional[Dict[str, Any]] = None,
    ):
        super().__init__(
            message=message,
            error_code="MONGO_ERROR",
            status_code=500,
            details={"original_error": str(original_error) if original_error else None, **(details or {})},
        )

    @property
    def hint(self) -> str:
        return (
            "1. Check MONGO_URL and MONGO_DB_NAME in your environment / .env\n"
            "2. Ensure the MongoDB server is reachable (mongosh / ping)\n"
            "3. Confirm Beanie document models are listed in init_beanie()"
        )


class ValidationCustomError(BaseCustomError):
    """Validation related errors."""

    def __init__(self, message: str, original_error: Optional[ValidationError] = None, details: Optional[Dict[str, Any]] = None):
        super().__init__(
            message=message,
            error_code="VALIDATION_ERROR",
            status_code=422,
            details={"validation_errors": original_error.errors() if original_error else None, **(details or {})},
        )


class NotFoundError(BaseCustomError):
    """Resource not found error."""

    def __init__(self, message: str, resource_type: str, resource_id: Any, details: Optional[Dict[str, Any]] = None):
        self._resource_type = resource_type
        self._resource_id = resource_id
        super().__init__(
            message=message,
            error_code="NOT_FOUND",
            status_code=404,
            details={"resource_type": resource_type, "resource_id": str(resource_id), **(details or {})},
        )

    @property
    def hint(self) -> str:
        return f"Resource '{self._resource_type}' with ID '{self._resource_id}' was not found.\nCheck that the ID is correct and the resource exists."


class AuthenticationError(BaseCustomError):
    """Authentication related errors."""

    def __init__(self, message: str, details: Optional[Dict[str, Any]] = None):
        super().__init__(message=message, error_code="AUTHENTICATION_ERROR", status_code=401, details=details)


def handle_exception(error: Exception) -> BaseCustomError:
    """Convert various exceptions to BaseCustomError."""
    if isinstance(error, BaseCustomError):
        return error
    try:
        from sqlalchemy.exc import SQLAlchemyError
    except ImportError:
        SQLAlchemyError = ()  # type: ignore[assignment,misc]
    if isinstance(error, SQLAlchemyError):
        return DatabaseError(message="Database operation failed", original_error=error)
    try:
        from pymongo.errors import PyMongoError
    except ImportError:
        PyMongoError = ()  # type: ignore[assignment,misc]
    if isinstance(error, PyMongoError):
        return MongoError(message="MongoDB operation failed", original_error=error)
    if isinstance(error, ValidationError):
        return ValidationCustomError(message="Validation failed", original_error=error)
    if isinstance(error, HTTPException):
        return BaseCustomError(message=error.detail, error_code="HTTP_ERROR", status_code=error.status_code)
    return BaseCustomError(message="Internal server error", error_code="INTERNAL_SERVER_ERROR")
