"""HassCast integration for Home Assistant OS."""

import probatio as vol
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service

from .coordinator import DOMAIN, Coordinator

PLATFORMS = [
    Platform.BINARY_SENSOR,
    Platform.SENSOR,
    Platform.MEDIA_PLAYER,
    Platform.SELECT,
    Platform.SWITCH,
]
COMMANDS = {
    "play_playlist": "play",
    "stop": "stop",
    "pause": "pause",
    "resume": "resume",
    "next": "next",
    "previous": "previous",
    "restart": "restart",
    "show_image": "image",
    "resume_schedule": "auto",
    "countdown": "countdown",
    "end_countdown": "return",
    "sync_group": "sync",
}
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass, config):
    async def control(entities, call):
        if not entities:
            return
        coordinator = entities[0].coordinator
        options = {}
        if call.service == "play_playlist":
            options["playlist"] = coordinator.resolve("lists", call.data["playlist"])
        elif call.service == "show_image":
            options["image"] = coordinator.resolve("images", call.data["image"])
            options["duration"] = call.data["duration"]
        # One request for all HA targets, including devices and areas.
        targets = [
            entity.screen for entity in sorted(entities, key=lambda x: x.entity_id)
        ]
        await coordinator.command(COMMANDS[call.service], targets, **options)

    for name in COMMANDS:
        schema = {}
        if name == "play_playlist":
            schema = {vol.Required("playlist"): cv.string}
        if name == "show_image":
            schema = {
                vol.Required("image"): cv.string,
                vol.Optional("duration", default=60): vol.All(
                    vol.Coerce(int), vol.Range(min=5, max=86400)
                ),
            }
        service.async_register_batched_platform_entity_service(
            hass,
            DOMAIN,
            name,
            entity_domain=Platform.MEDIA_PLAYER,
            schema=schema,
            func=control,
        )

    async def catalog(call):
        entry = service.async_get_config_entry(hass, DOMAIN, None)
        coordinator = entry.runtime_data
        await coordinator.async_refresh()
        data = coordinator.data
        return {"playlists": data["lists"], "images": data["images"]}

    service.async_register_admin_service(
        hass,
        DOMAIN,
        "catalog",
        catalog,
        schema=vol.Schema({}),
        supports_response=SupportsResponse.ONLY,
    )
    return True


async def async_setup_entry(hass, entry):
    coordinator = Coordinator(hass, entry)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
