"""The updater of one gauge."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    FluvigilAuthError,
    FluvigilClient,
    FluvigilError,
    FluvigilNoValueError,
    FluvigilRateLimitError,
    GaugeState,
)
from .const import CONF_STATION_ID, DOMAIN, UPDATE_INTERVAL
from .key_check import KeyCheck

_LOGGER = logging.getLogger(__name__)


class FluvigilCoordinator(DataUpdateCoordinator[GaugeState | None]):
    """One updater per gauge subentry, shared by all of its entities.

    Deliberately not one per entity: the request cost would otherwise grow with every entity
    of a gauge. The key check is shared by all gauges of the account.

    The data is None while the service delivers nothing for the gauge. That is not a failed
    update: the gauge stays loaded and picks the value up when it returns.
    """

    def __init__(
        self,
        hass: HomeAssistant,
        entry: ConfigEntry,
        subentry: ConfigSubentry,
        client: FluvigilClient,
        key_check: KeyCheck,
    ) -> None:
        station_id = subentry.data[CONF_STATION_ID]
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN} {station_id}",
            update_interval=UPDATE_INTERVAL,
            config_entry=entry,
        )
        self._client = client
        self._key_check = key_check
        self._station_id = station_id
        self._gauge_label = f"{subentry.title} ({station_id})"
        self._has_value = True

    async def _async_update_data(self) -> GaugeState | None:
        try:
            await self._key_check.async_verify_when_due()
            state = await self._client.async_get_state(self._station_id)
        except FluvigilNoValueError:
            state = None
        except FluvigilAuthError as error:
            # The value itself was refused. Polling goes on, so it returns by itself if the
            # service answers again.
            self._key_check.ask_for_new_key()
            raise UpdateFailed(str(error)) from error
        except FluvigilRateLimitError as error:
            raise UpdateFailed(
                "Fluvigil rate limit reached — the account's hourly budget is used up"
            ) from error
        except FluvigilError as error:
            # UpdateFailed marks the entities unavailable. That is the point: a gauge reading
            # that is hours old must not keep being presented as the current one.
            raise UpdateFailed(str(error)) from error

        self._log_value_change(state)

        return state

    def _log_value_change(self, state: GaugeState | None) -> None:
        """Say once that a value went missing, and once that it is back."""
        has_value = state is not None and state.value_centimeters is not None

        if has_value == self._has_value:
            return

        self._has_value = has_value

        if has_value:
            _LOGGER.info("Fluvigil provides a value again for gauge %s", self._gauge_label)
            return

        _LOGGER.warning(
            "Fluvigil currently provides no value for gauge %s; its sensor stays "
            "unavailable until a value returns",
            self._gauge_label,
        )
