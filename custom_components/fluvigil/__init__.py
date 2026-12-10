"""The Fluvigil integration: German water levels from one source."""

from __future__ import annotations

import asyncio

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_API_KEY, CONF_URL, Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .api import FluvigilClient
from .const import DEFAULT_BASE_URL, DOMAIN, SUBENTRY_TYPE_GAUGE
from .coordinator import FluvigilCoordinator
from .key_check import KeyCheck
from .migration import async_migrate_gauge_entries

PLATFORMS: list[Platform] = [Platform.SENSOR]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

# One coordinator per gauge, by subentry id.
type FluvigilConfigEntry = ConfigEntry[dict[str, FluvigilCoordinator]]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    # Here and not in `async_migrate_entry`: merging entries has to happen before any of
    # them is set up.
    await async_migrate_gauge_entries(hass)

    return True


async def async_setup_entry(hass: HomeAssistant, entry: FluvigilConfigEntry) -> bool:
    client = FluvigilClient(
        session=async_get_clientsession(hass),
        api_key=entry.data[CONF_API_KEY],
        base_url=entry.data.get(CONF_URL, DEFAULT_BASE_URL),
    )
    key_check = KeyCheck(hass, entry, client)
    coordinators = {
        subentry.subentry_id: FluvigilCoordinator(hass, entry, subentry, client, key_check)
        for subentry in entry.get_subentries_of_type(SUBENTRY_TYPE_GAUGE)
    }
    await _async_first_refresh(list(coordinators.values()))

    entry.runtime_data = coordinators
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    # Gauges are added and removed while the entry is loaded.
    entry.async_on_unload(entry.add_update_listener(_async_reload))

    return True


async def _async_first_refresh(coordinators: list[FluvigilCoordinator]) -> None:
    """Fail setup loudly only if no gauge at all could be fetched.

    One failing gauge must not take the others down: it stays unavailable and is asked
    again with the next update. A gauge without a value is not a failure.
    """
    await asyncio.gather(*(coordinator.async_refresh() for coordinator in coordinators))

    if coordinators and not any(item.last_update_success for item in coordinators):
        raise ConfigEntryNotReady(str(coordinators[0].last_exception))


async def _async_reload(hass: HomeAssistant, entry: FluvigilConfigEntry) -> None:
    hass.config_entries.async_schedule_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FluvigilConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
