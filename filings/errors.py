"""Failures a visitor can be told about, each phrased as one clear sentence."""

from datetime import datetime


class FilingsError(Exception):
    """Base for expected failures. The message is safe to show to anyone."""


class NotFound(FilingsError):
    pass


class BadRequest(FilingsError):
    pass


class Unavailable(FilingsError):
    """A service we depend on didn't respond."""


class PaidCallRefused(FilingsError):
    """The cost guard stopped a call that isn't provably free."""


class QuotaSpent(FilingsError):
    def __init__(self, message: str, resets_at: datetime) -> None:
        super().__init__(message)
        self.resets_at = resets_at
