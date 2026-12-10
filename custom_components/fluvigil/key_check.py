"""Noticing a rejected API key, once per account however many gauges it has."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.util import dt as dt_util

from .api import FluvigilAuthError, FluvigilClient, FluvigilError
from .const import KEY_CHECK_INTERVAL

_LOGGER = logging.getLogger(__name__)


class KeyCheck:
    """Shared by the gauges of one entry, so the key is asked about once and not per gauge."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, client: FluvigilClient) -> None:
        self._hass = hass
        self._entry = entry
        self._client = client
        self._lock = asyncio.Lock()
        self._checked_at: datetime | None = None
        self._rejected = False

    async def async_verify_when_due(self) -> None:
        async with self._lock:
            now = dt_util.utcnow()

            if self._checked_at and now - self._checked_at < KEY_CHECK_INTERVAL:
                return

            try:
                await self._client.async_verify_key()
            except FluvigilAuthError:
                self.ask_for_new_key()
            except FluvigilError as error:
                # Only a rejection counts. A check that could not be made is repeated with
                # the next update.
                _LOGGER.debug("Could not check the API key: %s", error)
                return
            else:
                self._rejected = False

            self._checked_at = now

    @callback
    def ask_for_new_key(self) -> None:
        """Open the re-authentication dialog without giving up the readings.

        The values are public and stay true without a key; only the limits of the account's
        tier are lost. An automation that depends on the level must not go blind over that.
        """
        if not self._rejected:
            self._rejected = True
            _LOGGER.warning(
                "Fluvigil rejects the API key of %s; enter a new one to restore the limits "
                "of your tier",
                self._entry.title,
            )

        # Does nothing while a dialog for this entry is already open.
        self._entry.async_start_reauth(self._hass)
