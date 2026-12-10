"""Merges the one-entry-per-gauge layout of 0.1 and 0.2 into one entry per account.

Entity ids, unique ids, device identifiers, names and areas stay: entities and devices are
moved to the new owner, never recreated. Safe to run again after an interrupted run.
"""

from __future__ import annotations

import logging
from types import MappingProxyType

from homeassistant.config_entries import ConfigEntry, ConfigSubentry
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .account import account_title, account_unique_id
from .const import (
    CONF_STATION_ID,
    CONF_STATION_NAME,
    DEFAULT_BASE_URL,
    DOMAIN,
    SUBENTRY_TYPE_GAUGE,
)

_LOGGER = logging.getLogger(__name__)

_GAUGE_VERSION = 1
_ACCOUNT_VERSION = 2


async def async_migrate_gauge_entries(hass: HomeAssistant) -> None:
    # Enabled entries first, so an account stays enabled if one of its gauges is.
    entries = sorted(
        hass.config_entries.async_entries(DOMAIN), key=lambda entry: entry.disabled_by is not None
    )
    accounts = {
        entry.unique_id: entry for entry in entries if entry.version == _ACCOUNT_VERSION
    }

    for entry in entries:
        if entry.version != _GAUGE_VERSION:
            continue

        url = entry.data.get(CONF_URL, DEFAULT_BASE_URL)
        account_id = account_unique_id(url, entry.data[CONF_API_KEY])
        account = accounts.setdefault(account_id, entry)
        _move_gauge(hass, entry, account)

        if account is not entry:
            await hass.config_entries.async_remove(entry.entry_id)
            continue

        hass.config_entries.async_update_entry(
            entry,
            data={CONF_API_KEY: entry.data[CONF_API_KEY], CONF_URL: url},
            title=account_title(url),
            unique_id=account_id,
            version=_ACCOUNT_VERSION,
        )

    if accounts:
        _LOGGER.debug("Fluvigil has %s account entries", len(accounts))


def _move_gauge(hass: HomeAssistant, entry: ConfigEntry, account: ConfigEntry) -> None:
    """Turn an entry's gauge into a subentry of the account and hand it its registry items."""
    subentry = _gauge_subentry(hass, entry, account)
    # A disabled gauge merged into an enabled account has to stay disabled.
    keep_disabled = entry.disabled_by is not None and account.disabled_by is None
    entities = er.async_get(hass)
    devices = dr.async_get(hass)

    # Entities first: moving the device away would otherwise take them with it.
    for entity in er.async_entries_for_config_entry(entities, entry.entry_id):
        disabled_by = entity.disabled_by

        if keep_disabled and disabled_by is er.RegistryEntryDisabler.CONFIG_ENTRY:
            disabled_by = er.RegistryEntryDisabler.DEVICE

        entities.async_update_entity(
            entity.entity_id,
            config_entry_id=account.entry_id,
            config_subentry_id=subentry.subentry_id,
            disabled_by=disabled_by,
        )

    for device in dr.async_entries_for_config_entry(devices, entry.entry_id):
        if device.config_subentry_id == subentry.subentry_id:
            continue

        # Left out unless needed: the "not set" sentinel changed its name in HA 2026.12.
        disabled = {"disabled_by": dr.DeviceEntryDisabler.USER} if keep_disabled else {}
        devices.async_update_device(
            device.id,
            **disabled,
            new_config_entry_id=account.entry_id,
            new_config_subentry_id=subentry.subentry_id,
        )


def _gauge_subentry(
    hass: HomeAssistant, entry: ConfigEntry, account: ConfigEntry
) -> ConfigSubentry:
    station_id = entry.data[CONF_STATION_ID]

    for existing in account.subentries.values():
        if existing.unique_id == station_id:
            return existing

    subentry = ConfigSubentry(
        data=MappingProxyType(
            {
                CONF_STATION_ID: station_id,
                CONF_STATION_NAME: entry.data.get(CONF_STATION_NAME, station_id),
            }
        ),
        subentry_type=SUBENTRY_TYPE_GAUGE,
        title=entry.title,
        unique_id=station_id,
    )
    hass.config_entries.async_add_subentry(account, subentry)

    return subentry
