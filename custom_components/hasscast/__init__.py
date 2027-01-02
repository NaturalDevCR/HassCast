"""HassCast integration for Home Assistant OS."""

import probatio as vol
from homeassistant.const import Platform
from homeassistant.core import SupportsResponse, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import service
from homeassistant.helpers.update_coordinator import UpdateFailed

from .coordinator import DOMAIN, Coordinator
from .entity import adopt
from .media import origin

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
    "identify": "identify",
    "show_text": "text",
    "clear_text": "clear_text",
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
        elif call.service == "show_text":
            options.update(
                {
                    k: call.data[k]
                    for k in ("text", "style", "position", "duration")
                    if k in call.data
                }
            )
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
        if name == "show_text":
            schema = {
                vol.Optional("text", default=""): cv.string,
                vol.Optional("style", default="message"): vol.In(
                    ("message", "ticker", "clock")
                ),
                vol.Optional("position", default="bottom"): vol.In(("top", "bottom")),
                vol.Optional("duration"): vol.All(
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

    async def import_media(call):
        entry = service.async_get_config_entry(hass, DOMAIN, None)
        coordinator = entry.runtime_data
        media = call.data["media"]
        found = await origin(
            hass, media["media_content_id"], media.get("media_content_type"), None
        )
        if "item" in found:
            raise ServiceValidationError("That content is already in the library.")
        playlist = call.data.get("playlist")
        try:
            result = await coordinator.client.request(
                {
                    **found,
                    "name": call.data.get("name", ""),
                    "category": call.data.get("category", ""),
                    "playlist": coordinator.resolve("lists", playlist)
                    if playlist
                    else "",
                },
                "library",
                900,
            )
        except UpdateFailed as exc:
            raise HomeAssistantError(str(exc)) from exc
        await coordinator.async_request_refresh()
        return result

    hass.services.async_register(
        DOMAIN,
        "import_media",
        import_media,
        schema=vol.Schema(
            {
                vol.Required("media"): vol.Schema(
                    {
                        vol.Required("media_content_id"): cv.string,
                        vol.Optional("media_content_type"): cv.string,
                    },
                    extra=vol.ALLOW_EXTRA,
                ),
                vol.Optional("name"): cv.string,
                vol.Optional("category"): cv.string,
                vol.Optional("playlist"): cv.string,
            }
        ),
        supports_response=SupportsResponse.OPTIONAL,
    )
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
    adopt(hass, entry, coordinator.data)
    known = {r.get("replaces") for r in coordinator.data["screens"].values()}

    @callback
    def replaced():
        """Entities change their identity only while they are not loaded."""
        now = {r.get("replaces") for r in coordinator.data["screens"].values()}
        if now - known:
            known.update(now)
            hass.config_entries.async_schedule_reload(entry.entry_id)

    entry.async_on_unload(coordinator.async_add_listener(replaced))
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass, entry):
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
