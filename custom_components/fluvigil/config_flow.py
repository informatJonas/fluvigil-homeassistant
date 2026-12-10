"""Account dialog: an API key once. Later, a new key for a rejected one."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    SOURCE_USER,
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    FlowType,
    SubentryFlowContext,
)
from homeassistant.const import CONF_API_KEY, CONF_URL
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .account import account_title, account_unique_id
from .api import FluvigilClient, FluvigilError
from .const import DEFAULT_BASE_URL, DOMAIN, SUBENTRY_TYPE_GAUGE
from .errors import error_key
from .gauge_flow import GaugeSubentryFlow


class FluvigilConfigFlow(ConfigFlow, domain=DOMAIN):
    """One entry per account. Its gauges are subentries, added without the key."""

    VERSION = 2

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_TYPE_GAUGE: GaugeSubentryFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        url = DEFAULT_BASE_URL

        if user_input is not None:
            api_key = user_input[CONF_API_KEY].strip()
            url = user_input.get(CONF_URL, DEFAULT_BASE_URL)

            try:
                # Verified here rather than at first fetch: a bad key must be rejected while
                # the user is still in the dialog, not hours later as a silent gap.
                await self._async_verify(api_key, url)
            except FluvigilError as error:
                errors["base"] = error_key(error)
            else:
                await self.async_set_unique_id(account_unique_id(url, api_key))
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=account_title(url), data={CONF_API_KEY: api_key, CONF_URL: url}
                )

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_API_KEY): str,
                    vol.Optional(CONF_URL, default=url): str,
                }
            ),
            errors=errors,
        )

    async def async_on_create_entry(self, result: ConfigFlowResult) -> ConfigFlowResult:
        """Continue with the first gauge; an account without one shows nothing."""
        flow = await self.hass.config_entries.subentries.async_init(
            (result["result"].entry_id, SUBENTRY_TYPE_GAUGE),
            context=SubentryFlowContext(source=SOURCE_USER),
        )
        result["next_flow"] = (FlowType.CONFIG_SUBENTRIES_FLOW, flow["flow_id"])

        return result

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
            api_key = user_input[CONF_API_KEY].strip()
            url = entry.data.get(CONF_URL, DEFAULT_BASE_URL)
            unique_id = account_unique_id(url, api_key)
            other = self.hass.config_entries.async_entry_for_domain_unique_id(DOMAIN, unique_id)

            try:
                await self._async_verify(api_key, url)
            except FluvigilError as error:
                errors["base"] = error_key(error)
            else:
                if other and other.entry_id != entry.entry_id:
                    errors["base"] = "key_in_use"
                else:
                    return self._replace_key(entry, api_key, unique_id)

        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema({vol.Required(CONF_API_KEY): str}),
            errors=errors,
        )

    def _replace_key(self, entry: ConfigEntry, api_key: str, unique_id: str) -> ConfigFlowResult:
        changed = self.hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_API_KEY: api_key}, unique_id=unique_id
        )

        # A loaded entry reloads itself on a change; one that is not has no listener.
        if not (changed and entry.update_listeners):
            self.hass.config_entries.async_schedule_reload(entry.entry_id)

        return self.async_abort(reason="reauth_successful")

    async def _async_verify(self, api_key: str, url: str) -> None:
        client = FluvigilClient(
            session=async_get_clientsession(self.hass), api_key=api_key, base_url=url
        )
        await client.async_verify_key()
