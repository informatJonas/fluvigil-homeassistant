"""Which dialog message belongs to which failure."""

from __future__ import annotations

from .api import (
    FluvigilAuthError,
    FluvigilError,
    FluvigilNoValueError,
    FluvigilRateLimitError,
)

_ERROR_KEYS: tuple[tuple[type[FluvigilError], str], ...] = (
    (FluvigilAuthError, "invalid_auth"),
    (FluvigilRateLimitError, "rate_limited"),
    (FluvigilNoValueError, "no_value"),
)


def error_key(error: FluvigilError) -> str:
    return next(
        (key for kind, key in _ERROR_KEYS if isinstance(error, kind)), "cannot_connect"
    )
