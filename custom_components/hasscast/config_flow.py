"""Pair only with a local Supervisor app, never send a credential to a user URL."""

import probatio as vol
from homeassistant import config_entries
from homeassistant.helpers.update_coordinator import UpdateFailed

from .coordinator import DOMAIN, Client


class ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1
    _slug = None

    async def async_step_hassio(self, discovery_info):
        self._slug = discovery_info.slug
        await self.async_set_unique_id(self._slug)
        self._abort_if_unique_id_configured()
        return await self.async_step_confirm()

    async def async_step_user(self, user_input=None):
        return await self._pair("user", user_input)

    async def async_step_confirm(self, user_input=None):
        return await self._pair("confirm", user_input)

    async def _pair(self, step, user_input):
        if self._async_current_entries(include_ignore=False):
            return self.async_abort(reason="already_configured")
        errors = {}
        if user_input is not None:
            client = Client(self.hass, self._slug)
            try:
                await client.request()
            except UpdateFailed:
                errors["base"] = "cannot_connect"
            else:
                await self.async_set_unique_id(client.slug)
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="HassCast", data={"slug": client.slug}
                )
        return self.async_show_form(
            step_id=step, data_schema=vol.Schema({}), errors=errors
        )
