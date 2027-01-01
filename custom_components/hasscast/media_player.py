from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerState,
)
from homeassistant.components.media_player import MediaPlayerEntityFeature as Feature

from .entity import HassCastEntity, add_screens


class Player(HassCastEntity, MediaPlayerEntity):
    _attr_supported_features = (
        Feature.PLAY
        | Feature.PAUSE
        | Feature.STOP
        | Feature.PREVIOUS_TRACK
        | Feature.NEXT_TRACK
    )

    def __init__(self, coordinator, screen):
        super().__init__(coordinator, screen, "player", None, "mdi:cast-connected")

    @property
    def state(self):
        return {
            "playing": MediaPlayerState.PLAYING,
            "paused": MediaPlayerState.PAUSED,
        }.get(self.status.get("mode"), MediaPlayerState.IDLE)

    @property
    def media_title(self):
        if self.status.get("countdown"):
            return "Cuenta atrás de fin de año"
        return self.data["images"].get(self.status.get("image"))

    @property
    def media_playlist(self):
        return self.data["lists"].get(self.status.get("playlist"))

    @property
    def extra_state_attributes(self):
        return {
            "countdown": self.status.get("countdown", False),
            **({} if self.television else {"cast_entity": self.screen}),
            "confirmed": self.status.get("confirmed"),
            "playlist_id": self.status.get("playlist"),
            "schedule_id": self.status.get("rule"),
        }

    async def async_media_play(self):
        if self.state == MediaPlayerState.PAUSED:
            await self.send("resume")
        elif self.state != MediaPlayerState.PLAYING:
            await self.send("play")

    async def async_media_pause(self):
        await self.send("pause")

    async def async_media_stop(self):
        await self.send("stop")

    async def async_media_next_track(self):
        await self.send("next")

    async def async_media_previous_track(self):
        await self.send("previous")


async def async_setup_entry(hass, entry, async_add_entities):
    add_screens(entry, async_add_entities, Player)
