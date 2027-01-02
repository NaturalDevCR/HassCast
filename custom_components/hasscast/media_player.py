from datetime import UTC, datetime

from homeassistant.components.media_player import (
    MediaPlayerEntity,
    MediaPlayerState,
)
from homeassistant.components.media_player import MediaPlayerEntityFeature as Feature

from .entity import HassCastEntity, add_screens
from .media import ITEM, PLAYLIST, browse, origin

OPTIONS = ("loop", "duration", "sound", "transition", "title")


class Player(HassCastEntity, MediaPlayerEntity):
    _attr_name = None
    _features = (
        Feature.PLAY
        | Feature.PAUSE
        | Feature.STOP
        | Feature.PREVIOUS_TRACK
        | Feature.NEXT_TRACK
        | Feature.PLAY_MEDIA
        | Feature.BROWSE_MEDIA
    )

    def __init__(self, coordinator, screen):
        super().__init__(coordinator, screen, "player", "mdi:television-play")

    @property
    def supported_features(self):
        # Earlier versions of the app have no volume.
        volume = Feature.VOLUME_SET if self.data.get("display") else Feature(0)
        return self._features | volume

    @property
    def volume_level(self):
        if not self.data.get("display"):
            return None
        return self.data["screens"].get(self.screen, {}).get("volume", 100) / 100

    async def async_set_volume_level(self, volume):
        await self.send("volume", level=round(volume * 100))

    @property
    def state(self):
        if self.status.get("preparing"):
            return MediaPlayerState.BUFFERING
        return {
            "playing": MediaPlayerState.PLAYING,
            "paused": MediaPlayerState.PAUSED,
        }.get(self.status.get("mode"), MediaPlayerState.IDLE)

    @property
    def media_title(self):
        if self.status.get("countdown"):
            return "New Year countdown"
        return self.status.get("title") or self.data["images"].get(
            self.status.get("image")
        )

    @property
    def media_playlist(self):
        return self.data["lists"].get(self.status.get("playlist"))

    @property
    def media_content_id(self):
        # Exactly what was sent, so scripts can recognise their own content.
        return self.status.get("content")

    @property
    def media_content_type(self):
        return self.status.get("kind")

    @property
    def media_image_hash(self):
        # Home Assistant asks for the picture again when this changes.
        return self.status.get("picture")

    async def async_get_media_image(self):
        data = await self.coordinator.picture(self.status.get("image"), "hd")
        return data, "image/jpeg" if data else None

    async def async_get_browse_image(
        self, media_content_type, media_content_id, media_image_id=None
    ):
        item = media_content_id.removeprefix(ITEM).removeprefix(PLAYLIST)
        known = item in self.data["images"] or item in self.data["lists"]
        data = await self.coordinator.picture(item, "thumb") if known else None
        return data, "image/jpeg" if data else None

    @property
    def media_duration(self):
        return self.status.get("duration")

    @property
    def media_position(self):
        if "started" in self.status:
            return 0
        return self.status.get("position")

    @property
    def media_position_updated_at(self):
        started = self.status.get("started")
        return datetime.fromtimestamp(started, UTC) if started else None

    @property
    def extra_state_attributes(self):
        return {
            "countdown": self.status.get("countdown", False),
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

    async def async_play_media(self, media_type, media_id, **kwargs):
        if media_id.startswith(PLAYLIST):
            playlist = media_id.removeprefix(PLAYLIST)
            await self.coordinator.together("play", self.screen, playlist=playlist)
            return
        extra = kwargs.get("extra") or {}
        found = await origin(self.hass, media_id, media_type, self.entity_id)
        await self.coordinator.together(
            "media",
            self.screen,
            uri=media_id,
            **found,
            **{k: extra[k] for k in OPTIONS if extra.get(k) is not None},
        )

    async def async_browse_media(self, media_content_type=None, media_content_id=None):
        def thumbnail(media_id):
            if self.data.get("pictures"):
                return self.get_browse_image_url("hasscast", media_id)
            return None

        return await browse(self.hass, self.data, media_content_id or "", thumbnail)


async def async_setup_entry(hass, entry, async_add_entities):
    add_screens(entry, async_add_entities, Player)
