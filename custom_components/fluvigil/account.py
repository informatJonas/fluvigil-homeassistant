"""How an account — one API key on one server — is told apart from another."""

from __future__ import annotations

import hashlib
from urllib.parse import urlsplit

from .const import DEFAULT_BASE_URL


def account_unique_id(base_url: str, api_key: str) -> str:
    """A fingerprint of key and server; the service offers no account id.

    Not salted at random: the same key has to give the same id again. The key is a long
    random token, so the hash does not give it away.
    """
    source = f"fluvigil\0{base_url.rstrip('/')}\0{api_key}"

    return hashlib.sha256(source.encode()).hexdigest()


def account_title(base_url: str) -> str:
    """Never carries any part of the key."""
    if base_url.rstrip("/") == DEFAULT_BASE_URL:
        return "Fluvigil"

    return f"Fluvigil ({urlsplit(base_url).netloc or base_url})"
