"""Setup dialog: an API key once, then one gauge per entry."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .api import (
    FluvigilAuthError,
    FluvigilClient,
    FluvigilError,
    FluvigilRateLimitError,
    StationSummary,
)
from .const import CONF_STATION_ID, CONF_STATION_NAME, DEFAULT_BASE_URL, DOMAIN

CONF_SEARCH = "search"


class FluvigilConfigFlow(ConfigFlow, domain=DOMAIN):
    """Key first, gauge second — a stored key is reused, and checked before it is."""

    VERSION = 1

    def __init__(self) -> None:
        self._api_key: str = ""
        self._base_url: str = DEFAULT_BASE_URL
        self._stations: list[StationSummary] = []
        self._rejected_key: str | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        existing = self._async_current_entries(include_ignore=False)

        if user_input is None and existing:
            self._api_key = existing[0].data[CONF_API_KEY]
            self._base_url = existing[0].data.get(CONF_URL, DEFAULT_BASE_URL)
            error = await self._async_check_key()

            if error is None:
                return await self.async_step_station()

            if error != "invalid_auth":
                return self.async_abort(reason=error)

            # Only a rejected key is worth asking about again.
            self._rejected_key = self._api_key
            errors["base"] = error

        if user_input is not None:
            self._api_key = user_input[CONF_API_KEY].strip()
            self._base_url = user_input.get(CONF_URL, DEFAULT_BASE_URL)
            error = await self._async_check_key()

            if error is None:
                if self._rejected_key is not None:
                    self._async_replace_key(self._rejected_key)

                return await self.async_step_station()

            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): str,
                    vol.Optional(CONF_URL, default=self._base_url): str,
                }
            ),
            errors=errors,
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            entry = self._get_reauth_entry()
            self._api_key = user_input[CONF_API_KEY].strip()
            self._base_url = entry.data.get(CONF_URL, DEFAULT_BASE_URL)
            error = await self._async_check_key()

            if error is None:
                self._async_replace_key(entry.data[CONF_API_KEY])
                return self.async_abort(reason="reauth_successful")

            errors["base"] = error

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): str}),
            errors=errors,
        )

    async def async_step_station(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None and CONF_STATION_ID in user_input:
            return await self._create_entry(user_input[CONF_STATION_ID])

        if user_input is not None:
            try:
                self._stations = await self._build_client().async_search_stations(
                    user_input[CONF_SEARCH]
                )
            except FluvigilError:
                errors["base"] = "cannot_connect"
            else:
                if not self._stations:
                    errors["base"] = "no_stations_found"
                else:
                    return await self.async_step_pick()

        return self.async_show_form(
            step_id="station",
            data_schema=vol.Schema({vol.Required(CONF_SEARCH): str}),
            errors=errors,
        )

    async def async_step_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return await self._create_entry(user_input[CONF_STATION_ID])

        options = [
            SelectOptionDict(value=station.station_id, label=station.label)
            for station in self._stations
        ]

        return self.async_show_form(
            step_id="pick",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_STATION_ID): SelectSelector(
                        SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def _create_entry(self, station_id: str) -> ConfigFlowResult:
        # One entry per gauge, so removing one gauge never touches another.
        await self.async_set_unique_id(station_id)
        self._abort_if_unique_id_configured()

        station = next(
            (candidate for candidate in self._stations if candidate.station_id == station_id),
            None,
        )
        title = station.label if station else station_id

        return self.async_create_entry(
            title=title,
            data={
                CONF_API_KEY: self._api_key,
                CONF_URL: self._base_url,
                CONF_STATION_ID: station_id,
                CONF_STATION_NAME: station.name if station else station_id,
            },
        )

    async def _async_check_key(self) -> str | None:
        """Returns the error key for the dialog, or None if the service accepts the key.

        Verified here rather than at first fetch: a bad key must be rejected while the user is
        still in the dialog, not hours later as a silent gap.
        """
        try:
            await self._build_client().async_verify_key()
        except FluvigilAuthError:
            return "invalid_auth"
        except FluvigilRateLimitError:
            return "rate_limited"
        except FluvigilError:
            return "cannot_connect"

        return None

    @callback
    def _async_replace_key(self, old_key: str) -> None:
        """Moves every entry on this server that used the old key to the current one.

        Entries with a different key belong to another account and stay as they are.
        """
        for entry in self._async_current_entries(include_ignore=False):
            if (
                entry.data[CONF_API_KEY] != old_key
                or entry.data.get(CONF_URL, DEFAULT_BASE_URL) != self._base_url
            ):
                continue

            self.hass.config_entries.async_update_entry(
                entry, data={**entry.data, CONF_API_KEY: self._api_key}
            )
            self.hass.config_entries.async_schedule_reload(entry.entry_id)

    def _build_client(self) -> FluvigilClient:
        return FluvigilClient(
            session=async_get_clientsession(self.hass),
            api_key=self._api_key,
            base_url=self._base_url,
        )
