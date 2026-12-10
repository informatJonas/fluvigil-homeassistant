"""Adding a gauge to an account: search, pick, done. The stored key is used."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntryState,
    ConfigSubentryFlow,
    SubentryFlowResult,
)
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.data_entry_flow import AbortFlow
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
)

from .api import FluvigilAuthError, FluvigilClient, FluvigilError, StationSummary
from .const import (
    CONF_STATION_ID,
    CONF_STATION_NAME,
    DEFAULT_BASE_URL,
    DOMAIN,
    SUBENTRY_TYPE_GAUGE,
)
from .errors import error_key

CONF_SEARCH = "search"


class GaugeSubentryFlow(ConfigSubentryFlow):
    """One gauge per subentry, so removing one never touches another."""

    def __init__(self) -> None:
        self._stations: list[StationSummary] = []

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        errors: dict[str, str] = {}

        if user_input is None:
            await self._async_require_working_key()
        else:
            try:
                self._stations = await self._build_client().async_search_stations(
                    user_input[CONF_SEARCH]
                )
            except FluvigilError as error:
                errors["base"] = error_key(error)
            else:
                if self._stations:
                    return await self.async_step_pick()

                errors["base"] = "no_stations_found"

        return self._show_search(errors)

    async def async_step_pick(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        if user_input is not None:
            return await self._create_gauge(user_input[CONF_STATION_ID])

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

    async def _async_require_working_key(self) -> None:
        # The search ignores a rejected key, so it has to be asked about on its own.
        try:
            await self._build_client().async_verify_key()
        except FluvigilAuthError as error:
            self._get_entry().async_start_reauth(self.hass)
            raise AbortFlow("invalid_auth") from error
        except FluvigilError as error:
            raise AbortFlow(error_key(error)) from error

    async def _create_gauge(self, station_id: str) -> SubentryFlowResult:
        station = next(
            (candidate for candidate in self._stations if candidate.station_id == station_id),
            None,
        )
        self._abort_if_gauge_configured({station_id, station.legacy_id if station else None})

        try:
            # Asked before the gauge exists: one without a value would otherwise become a
            # sensor that never shows anything, with no word on why.
            state = await self._build_client().async_get_state(station_id)
        except FluvigilError as error:
            return self._show_search({"base": error_key(error)})

        self._abort_if_gauge_configured({state.station_id})

        return self.async_create_entry(
            title=station.label if station else station_id,
            data={
                CONF_STATION_ID: station_id,
                CONF_STATION_NAME: station.name if station else station_id,
            },
            unique_id=station_id,
        )

    def _show_search(self, errors: dict[str, str]) -> SubentryFlowResult:
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_SEARCH): str}),
            errors=errors,
        )

    def _abort_if_gauge_configured(self, gauge_ids: set[str | None]) -> None:
        """Catches the same gauge under its other id, in every account."""
        if gauge_ids & self._configured_gauge_ids():
            raise AbortFlow("already_configured")

    def _configured_gauge_ids(self) -> set[str]:
        """Every id a gauge is known by without asking the service.

        The stored one may be the older `<source>:<id>`; a loaded gauge also holds the id
        the service last answered with.
        """
        ids: set[str] = set()

        for entry in self.hass.config_entries.async_entries(DOMAIN):
            ids.update(
                subentry.data[CONF_STATION_ID]
                for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_GAUGE)
            )

            if entry.state is ConfigEntryState.LOADED:
                ids.update(
                    coordinator.data.station_id
                    for coordinator in entry.runtime_data.values()
                    if coordinator.data
                )

        return ids

    def _build_client(self) -> FluvigilClient:
        data = self._get_entry().data

        return FluvigilClient(
            session=async_get_clientsession(self.hass),
            api_key=data[CONF_API_KEY],
            base_url=data.get(CONF_URL, DEFAULT_BASE_URL),
        )
