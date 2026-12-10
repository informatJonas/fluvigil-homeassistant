"""The setup dialog and the entity it produces, driven inside a real Home Assistant.

These need the framework, which the API-client tests deliberately avoid — but the acceptance
criteria that matter most live exactly here: a bad key must be refused while the user is
still looking at the dialog, and afterwards a sensor must exist with a value, a unit and the
time the gauge was actually read.
"""

import pytest
from answers import answer
from homeassistant.config_entries import SOURCE_REAUTH
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
from service import (
    BASE_URL,
    MV_OLD_ID,
    MV_PUBLIC_ID,
    OLD_ID,
    PUBLIC_ID,
    VALID_KEY,
    account_entry,
    add_account,
    add_first_gauge,
    pick_gauge,
    serve_key,
    serve_search,
    serve_state,
    set_up,
    start_gauge,
)


def serve_old_app(mocker: AiohttpClientMocker) -> None:
    serve_key(mocker)
    serve_search(mocker, answer("old_app/search_cologne"))
    serve_state(mocker, OLD_ID, "old_app/state_cologne")


async def test_bad_key_is_refused_in_the_dialog(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_key(aioclient_mock, status=401)

    result = await add_account(hass, api_key="pm_fake_wrong_key")

    # Still on the form, with a message — not accepted and then silently useless.
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_setup_produces_an_account_with_a_water_level_sensor(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, caplog
) -> None:
    serve_old_app(aioclient_mock)

    result = await add_first_gauge(hass, OLD_ID)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    (entry,) = hass.config_entries.async_entries("fluvigil")
    # Neither title nor unique id gives the key away.
    assert VALID_KEY not in f"{entry.title} {entry.unique_id} {caplog.text}"

    state = hass.states.get("sensor.koln_rhein_water_level")
    assert state is not None, [entity.entity_id for entity in hass.states.async_all()]
    assert state.state == "325"
    assert state.attributes["unit_of_measurement"] == "cm"
    # When the gauge was read, not when we fetched it — only the former says how fresh it is.
    assert state.attributes["measured_at"] == "2026-11-26T06:30:00+00:00"


async def test_a_further_gauge_is_added_without_asking_for_the_key(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_old_app(aioclient_mock)
    serve_search(aioclient_mock, answer("old_app/search_cologne"))
    entry = account_entry(hass, "pegelonline:other")
    serve_state(aioclient_mock, "pegelonline:other", "new_app/state_mv")
    await set_up(hass, entry)

    result = await start_gauge(hass, entry)

    assert result["step_id"] == "user"
    assert list(result["data_schema"].schema) == ["search"]

    result = await pick_gauge(hass, result["flow_id"], OLD_ID)

    assert result["type"] is FlowResultType.CREATE_ENTRY
    # The new gauge is live without a restart, beside the old one.
    assert sorted(state.state for state in hass.states.async_all("sensor")) == ["118", "325"]


async def test_the_same_key_cannot_be_set_up_twice(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_key(aioclient_mock)
    account_entry(hass)

    result = await add_account(hass)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_a_rejected_stored_key_asks_for_a_new_one_when_adding_a_gauge(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_key(aioclient_mock, status=401)
    entry = account_entry(hass)

    result = await start_gauge(hass, entry)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "invalid_auth"
    (flow,) = hass.config_entries.flow.async_progress_by_handler("fluvigil")
    assert flow["context"]["source"] == SOURCE_REAUTH


async def test_a_gauge_without_a_value_is_named_in_the_dialog(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_key(aioclient_mock)
    serve_search(aioclient_mock, {"stations": [{"id": MV_OLD_ID, "name": "Beispielpegel MV"}]})
    serve_state(aioclient_mock, MV_OLD_ID, "old_app/state_mv_not_found", status=404)
    entry = account_entry(hass)

    result = await pick_gauge(hass, (await start_gauge(hass, entry))["flow_id"], MV_OLD_ID)

    # Back at the search, so another gauge can be picked.
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "no_value"}
    assert not entry.subentries


async def test_the_new_app_offers_the_same_gauge_with_a_value_under_its_public_id(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_key(aioclient_mock)
    serve_search(aioclient_mock, answer("new_app/search_mv"))
    serve_state(aioclient_mock, MV_PUBLIC_ID, "new_app/state_mv")
    entry = account_entry(hass)

    await pick_gauge(hass, (await start_gauge(hass, entry))["flow_id"], MV_PUBLIC_ID)

    assert [gauge.unique_id for gauge in entry.subentries.values()] == [MV_PUBLIC_ID]


@pytest.mark.parametrize(
    ("stored_id", "picked_id", "search", "loaded"),
    [
        # Not loaded, so only the old id the search names beside the public one can tell.
        (OLD_ID, PUBLIC_ID, answer("new_app/search_cologne"), False),
        # Only the answer a loaded gauge already holds connects the two.
        (OLD_ID, PUBLIC_ID, {"stations": [{"id": PUBLIC_ID, "name": "Köln"}]}, True),
        # The reverse: only the state of the picked id names the public one.
        (PUBLIC_ID, OLD_ID, {"stations": [{"id": OLD_ID, "name": "Köln"}]}, False),
    ],
)
async def test_a_gauge_is_not_added_again_under_its_other_id(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    stored_id: str,
    picked_id: str,
    search: dict,
    loaded: bool,
) -> None:
    serve_key(aioclient_mock)
    serve_state(aioclient_mock, OLD_ID, "new_app/state_cologne")
    serve_state(aioclient_mock, PUBLIC_ID, "new_app/state_cologne")
    serve_search(aioclient_mock, search)
    # In another account on purpose: the sensor ids are unique across all of them.
    other = account_entry(hass, stored_id, api_key="pm_fake_other_key")
    entry = account_entry(hass, base_url=BASE_URL)

    if loaded:
        await set_up(hass, other)

    result = await pick_gauge(hass, (await start_gauge(hass, entry))["flow_id"], picked_id)

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
