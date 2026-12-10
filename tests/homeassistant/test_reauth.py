"""A key the service no longer accepts: how it is noticed and how one dialog replaces it."""

from datetime import timedelta

import pytest
from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import SOURCE_REAUTH, ConfigEntryState
from homeassistant.core import HomeAssistant
from pytest_homeassistant.common import async_fire_time_changed
from pytest_homeassistant.test_util.aiohttp import AiohttpClientMocker
from service import (
    BASE_URL,
    MV_PUBLIC_ID,
    OLD_ID,
    VALID_KEY,
    account_entry,
    serve_key,
    serve_state,
    set_up,
)

from custom_components.fluvigil.account import account_unique_id
from custom_components.fluvigil.const import UPDATE_INTERVAL

NEW_KEY = "pm_fake_new_key"
OTHER_KEY = "pm_fake_other_key"


def pending_reauth(hass: HomeAssistant) -> dict[str, str]:
    """Flow id of every open re-authentication, by the entry it belongs to."""
    return {
        flow["context"]["entry_id"]: flow["flow_id"]
        for flow in hass.config_entries.flow.async_progress_by_handler("fluvigil")
        if flow["context"]["source"] == SOURCE_REAUTH
    }


def serve_everything(mocker: AiohttpClientMocker, key_status: int) -> None:
    mocker.clear_requests()

    serve_key(mocker, status=key_status)
    serve_state(mocker, OLD_ID, "new_app/state_cologne")
    serve_state(mocker, MV_PUBLIC_ID, "new_app/state_mv")
    serve_state(mocker, "fp_OTHERKEY00", "new_app/state_cologne")


def sensor_values(hass: HomeAssistant) -> list[str]:
    return [state.state for state in hass.states.async_all("sensor")]


async def next_poll(hass: HomeAssistant, freezer: FrozenDateTimeFactory) -> None:
    """Lets the scheduled update happen: nothing here asks for it by hand."""
    freezer.tick(UPDATE_INTERVAL + timedelta(seconds=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done(wait_background_tasks=True)


async def test_a_key_revoked_during_operation_asks_for_a_new_one_and_keeps_reporting(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    serve_everything(aioclient_mock, key_status=200)
    entry = account_entry(hass, OLD_ID)
    await set_up(hass, entry)
    assert not pending_reauth(hass)

    # The state route keeps answering: it treats a revoked key as no key at all.
    serve_everything(aioclient_mock, key_status=401)
    freezer.tick(timedelta(hours=1))
    await next_poll(hass, freezer)

    assert list(pending_reauth(hass)) == [entry.entry_id]
    assert sensor_values(hass) == ["325"]

    # Only the value request decides whether there is a value, and polling goes on.
    aioclient_mock.clear_requests()
    serve_key(aioclient_mock, status=401)
    serve_state(aioclient_mock, OLD_ID, "new_app/state_cologne", status=500)
    await next_poll(hass, freezer)

    assert sensor_values(hass) == ["unavailable"]

    serve_everything(aioclient_mock, key_status=401)
    await next_poll(hass, freezer)

    assert sensor_values(hass) == ["325"]
    assert list(pending_reauth(hass)) == [entry.entry_id]


async def test_a_value_request_that_refuses_the_key_costs_the_value_until_it_answers_again(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, freezer: FrozenDateTimeFactory
) -> None:
    # Neither service generation does this today.
    serve_everything(aioclient_mock, key_status=200)
    entry = account_entry(hass, OLD_ID)
    await set_up(hass, entry)

    aioclient_mock.clear_requests()
    serve_state(aioclient_mock, OLD_ID, "new_app/me_rejected", status=401)
    await next_poll(hass, freezer)

    assert sensor_values(hass) == ["unavailable"]
    assert list(pending_reauth(hass)) == [entry.entry_id]

    serve_everything(aioclient_mock, key_status=200)
    await next_poll(hass, freezer)

    assert sensor_values(hass) == ["325"]


async def test_a_failing_key_check_does_not_take_the_sensor_down(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    serve_key(aioclient_mock, status=503)
    serve_state(aioclient_mock, OLD_ID, "old_app/state_cologne")
    entry = account_entry(hass, OLD_ID)

    await set_up(hass, entry)

    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.async_all("sensor")[0].state == "325"
    assert not pending_reauth(hass)


async def test_one_dialog_replaces_the_key_of_every_gauge_of_the_account(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    caplog,
) -> None:
    serve_everything(aioclient_mock, key_status=401)
    entry = account_entry(hass, OLD_ID, MV_PUBLIC_ID)
    other = account_entry(hass, "fp_OTHERKEY00", api_key=OTHER_KEY)
    await set_up(hass, entry)
    flows = pending_reauth(hass)
    # One dialog per account, not one per gauge. And still every gauge reports.
    assert set(flows) == {entry.entry_id, other.entry_id}
    assert sorted(sensor_values(hass)) == ["118", "325", "325"]

    serve_everything(aioclient_mock, key_status=200)
    result = await hass.config_entries.flow.async_configure(
        flows[entry.entry_id], {"api_key": f" {NEW_KEY} "}
    )
    await hass.async_block_till_done()

    assert result["reason"] == "reauth_successful"
    assert entry.state is ConfigEntryState.LOADED
    assert entry.data["api_key"] == NEW_KEY
    assert entry.unique_id == account_unique_id(BASE_URL, NEW_KEY)
    assert other.data["api_key"] == OTHER_KEY
    assert sorted(sensor_values(hass)) == ["118", "325", "325"]
    assert VALID_KEY not in caplog.text
    assert NEW_KEY not in caplog.text


@pytest.mark.parametrize(
    ("key_status", "new_key", "error"),
    [(401, NEW_KEY, "invalid_auth"), (200, OTHER_KEY, "key_in_use")],
)
async def test_an_unusable_new_key_changes_nothing(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    key_status: int,
    new_key: str,
    error: str,
) -> None:
    serve_everything(aioclient_mock, key_status=401)
    entry = account_entry(hass, OLD_ID)
    account_entry(hass, "fp_OTHERKEY00", api_key=OTHER_KEY)
    await set_up(hass, entry)
    flows = pending_reauth(hass)

    serve_everything(aioclient_mock, key_status=key_status)
    result = await hass.config_entries.flow.async_configure(
        flows[entry.entry_id], {"api_key": new_key}
    )

    assert result["errors"] == {"base": error}
    assert entry.data["api_key"] == VALID_KEY
