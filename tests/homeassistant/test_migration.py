"""The upgrade from one entry per gauge: nothing an automation refers to may change."""

from homeassistant.config_entries import ConfigEntryDisabler, ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
from service import account_entry, gauge_entry, serve_key, serve_state, set_up

# Three gauges of one real installation, all set up with the same key.
GAUGES = {
    "fp_ELSTERBERG": "Elsterberg (Weiße Elster)",
    "fp_GERALANGEN": "Gera-Langenberg (Weiße Elster)",
    "fp_GREIZ00000": "Greiz (Weiße Elster)",
}


def serve_gauges(mocker: AiohttpClientMocker) -> None:
    serve_key(mocker)

    for station_id in GAUGES:
        serve_state(mocker, station_id, "new_app/state_cologne")


def installed(hass: HomeAssistant, station_id: str, **kwargs) -> MockConfigEntry:
    """An entry with the device and entity that version 0.2 registered for it."""
    entry = gauge_entry(hass, station_id, title=GAUGES[station_id], **kwargs)
    disabled = entry.disabled_by is not None
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={("fluvigil", station_id)},
        name=entry.title,
        disabled_by=dr.DeviceEntryDisabler.CONFIG_ENTRY if disabled else None,
    )
    er.async_get(hass).async_get_or_create(
        "sensor",
        "fluvigil",
        f"{station_id}_water_level",
        config_entry=entry,
        device_id=device.id,
        suggested_object_id=f"pegel_{station_id.lower()}",
        disabled_by=er.RegistryEntryDisabler.CONFIG_ENTRY if disabled else None,
    )

    return entry


def snapshot(hass: HomeAssistant) -> dict[str, tuple]:
    """Everything of a sensor a user or an automation can see or has set."""
    devices = dr.async_get(hass)
    result = {}

    for entity in er.async_get(hass).entities.values():
        device = devices.async_get(entity.device_id)
        result[entity.unique_id] = (
            entity.entity_id,
            entity.id,
            entity.name,
            device.id,
            device.identifiers,
            device.name,
            device.name_by_user,
            device.area_id,
        )

    return result


async def test_the_entries_of_one_key_become_one_account_and_keep_their_identity(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_gauges(aioclient_mock)
    entries = [installed(hass, station_id) for station_id in GAUGES]
    area = ar.async_get(hass).async_create("Keller")
    entities = er.async_get(hass)
    devices = dr.async_get(hass)
    (greiz,) = er.async_entries_for_config_entry(entities, entries[2].entry_id)
    entities.async_update_entity(greiz.entity_id, name="Pumpenpegel")
    devices.async_update_device(greiz.device_id, name_by_user="Greiz unten", area_id=area.id)
    before = snapshot(hass)

    await set_up(hass, entries[0])

    (account,) = hass.config_entries.async_entries("fluvigil")
    assert account.state is ConfigEntryState.LOADED
    assert account.title == "Fluvigil (fluvigil.test)"
    assert {gauge.unique_id: gauge.title for gauge in account.subentries.values()} == GAUGES
    assert snapshot(hass) == before

    for entity in er.async_entries_for_config_entry(entities, account.entry_id):
        gauge = account.subentries[entity.config_subentry_id]
        assert entity.unique_id == f"{gauge.unique_id}_water_level"
        assert devices.async_get(entity.device_id).config_subentry_id == gauge.subentry_id
        assert hass.states.get(entity.entity_id).state == "325"


async def test_a_disabled_gauge_stays_disabled_and_another_key_stays_apart(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_gauges(aioclient_mock)
    disabled = installed(hass, "fp_ELSTERBERG", disabled_by=ConfigEntryDisabler.USER)
    enabled = installed(hass, "fp_GERALANGEN")
    installed(hass, "fp_GREIZ00000", api_key="pm_fake_other_key")

    await set_up(hass, enabled)

    accounts = hass.config_entries.async_entries("fluvigil")
    assert sorted(len(account.subentries) for account in accounts) == [1, 2]
    assert all(account.disabled_by is None for account in accounts)
    assert disabled not in accounts
    (sensor,) = [
        entity
        for entity in er.async_get(hass).entities.values()
        if entity.unique_id == "fp_ELSTERBERG_water_level"
    ]
    assert sensor.disabled
    assert dr.async_get(hass).async_get(sensor.device_id).disabled
    assert hass.states.get(sensor.entity_id) is None


async def test_an_interrupted_migration_is_finished_without_a_duplicate(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_gauges(aioclient_mock)
    # The account already holds the gauge, but its old entry was not removed yet.
    account = account_entry(hass, "fp_ELSTERBERG")
    (gauge,) = account.subentries.values()
    hass.config_entries.async_update_subentry(account, gauge, title=GAUGES["fp_ELSTERBERG"])
    installed(hass, "fp_ELSTERBERG")
    before = snapshot(hass)

    await set_up(hass, account)

    assert hass.config_entries.async_entries("fluvigil") == [account]
    assert len(account.subentries) == 1
    assert snapshot(hass) == before
