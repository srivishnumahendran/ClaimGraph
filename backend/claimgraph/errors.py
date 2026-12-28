"""Errors that are safe to show to users."""


class AppError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code, self.message, self.status = code, message, status


class NotFound(AppError):
    """Also used for items owned by another session, so ids reveal nothing."""

    def __init__(self, what: str = "item"):
        super().__init__("not_found", f"This {what} does not exist or is not available to you.", 404)


class IngestError(AppError):
    """A permanent problem with an uploaded file. Retrying will not help."""
