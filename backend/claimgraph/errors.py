"""Errors that are safe to show to users."""

from traceback import extract_tb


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


def where(e: BaseException) -> str:
    """Type and code location for logs. The message is left out: it may hold document text."""
    frames = extract_tb(e.__traceback__)
    last = frames[-1] if frames else None
    return f"{type(e).__name__} at {last.filename.rsplit('/', 1)[-1]}:{last.lineno}" if last else (
        type(e).__name__)
