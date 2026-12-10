"""A stand-in for Fluvigil inside the Home Assistant tests, and the entries talking to it.

HTTP is served by Home Assistant's own request mock, because that test environment blocks
real sockets on purpose.
"""

from typing import Any

from answers import answer
from homeassistant.config_entries import SOURCE_USER, FlowType
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import MockConfigEntry
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker

from custom_components.fluvigil.account import account_title, account_unique_id
from custom_components.fluvigil.coordinator import FluvigilCoordinator

BASE_URL = "https://fluvigil.test"
VALID_KEY = "pm_fake_valid_key"

OLD_ID = "pegelonline:a6ee8177-107b-47dd-bcfd-30960ccc6e9c"
PUBLIC_ID = "fp_7K3M9Q2XVD"
MV_OLD_ID = "lhp:MV_04406.0"
MV_PUBLIC_ID = "fp_4N8R2T6WBC"


def serve_key(mocker: AiohttpClientMocker, status: int = 200, base_url: str = BASE_URL) -> None:
    """`/me`: the only route on which the service rejects a key."""
    body = {"tier": "free", "limits": {}, "organizationId": None}

    if status == 401:
        body = answer("new_app/me_rejected")

    mocker.get(f"{base_url}/api/v1/me", json=body, status=status)


def serve_state(
    mocker: AiohttpClientMocker,
    station_id: str,
    recorded: str,
    status: int = 200,
    base_url: str = BASE_URL,
) -> None:
    mocker.get(
        f"{base_url}/api/v1/stations/{station_id}/state", json=answer(recorded), status=status
    )


def serve_search(mocker: AiohttpClientMocker, body: dict[str, Any]) -> None:
    mocker.get(f"{BASE_URL}/api/v1/stations", json=body)


def gauge_entry(
    hass: HomeAssistant,
    station_id: str = OLD_ID,
    api_key: str = VALID_KEY,
    base_url: str = BASE_URL,
    title: str | None = None,
    **kwargs: Any,
) -> MockConfigEntry:
    """An entry as versions 0.1 and 0.2 stored it: one per gauge."""
    entry = MockConfigEntry(
        domain="fluvigil",
        version=1,
        title=title or station_id,
        unique_id=station_id,
        data={
            "api_key": api_key,
            "url": base_url,
            "station_id": station_id,
            "station_name": station_id,
        },
        **kwargs,
    )
    entry.add_to_hass(hass)

    return entry


def account_entry(
    hass: HomeAssistant,
    *station_ids: str,
    api_key: str = VALID_KEY,
    base_url: str = BASE_URL,
) -> MockConfigEntry:
    """An account with one gauge subentry per station id."""
    entry = MockConfigEntry(
        domain="fluvigil",
        version=2,
        title=account_title(base_url),
        unique_id=account_unique_id(base_url, api_key),
        data={"api_key": api_key, "url": base_url},
        subentries_data=[
            {
                "data": {"station_id": station_id, "station_name": station_id},
                "subentry_type": "gauge",
                "title": station_id,
                "unique_id": station_id,
            }
            for station_id in station_ids
        ],
    )
    entry.add_to_hass(hass)

    return entry


def coordinator(entry: MockConfigEntry) -> FluvigilCoordinator:
    """The updater of the only gauge of an entry."""
    (only,) = entry.runtime_data.values()

    return only


async def set_up(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Loads the integration, which sets up every entry added so far."""
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def add_account(hass: HomeAssistant, api_key: str = VALID_KEY) -> dict:
    """Walks the account dialog and returns its final step."""
    flow = hass.config_entries.flow
    result = await flow.async_init("fluvigil", context={"source": SOURCE_USER})

    return await flow.async_configure(result["flow_id"], {"api_key": api_key, "url": BASE_URL})


async def start_gauge(hass: HomeAssistant, entry: MockConfigEntry) -> dict:
    """What the "Add gauge" button of an account does."""
    return await hass.config_entries.subentries.async_init(
        (entry.entry_id, "gauge"), context={"source": SOURCE_USER}
    )


async def pick_gauge(hass: HomeAssistant, flow_id: str, station_id: str) -> dict:
    """Searches and picks in an open gauge dialog and returns the final step."""
    flows = hass.config_entries.subentries
    result = await flows.async_configure(flow_id, {"search": "Köln"})
    result = await flows.async_configure(result["flow_id"], {"station_id": station_id})
    await hass.async_block_till_done()

    return result


async def add_first_gauge(hass: HomeAssistant, station_id: str) -> dict:
    """A new account, continued with its first gauge."""
    account = await add_account(hass)
    kind, flow_id = account["next_flow"]
    assert kind is FlowType.CONFIG_SUBENTRIES_FLOW

    return await pick_gauge(hass, flow_id, station_id)
