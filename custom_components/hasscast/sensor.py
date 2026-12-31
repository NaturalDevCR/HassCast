from datetime import UTC, datetime

from homeassistant.components.sensor import SensorEntity
from homeassistant.const import EntityCategory

from .entity import HassCastEntity, add_screens


class Count(HassCastEntity, SensorEntity):
    def __init__(self, coordinator, key, label, icon):
        super().__init__(coordinator, None, key, label, icon)
        self.key = key

    @property
    def native_value(self):
        return len(self.data[self.key])


class Image(HassCastEntity, SensorEntity):
    def __init__(self, coordinator, screen):
        super().__init__(
            coordinator, screen, "image", "Imagen actual", "mdi:image-outline"
        )

    @property
    def native_value(self):
        return self.data["images"].get(self.status.get("image"))

    @property
    def extra_state_attributes(self):
        return {
            k: self.status.get(k)
            for k in ("image", "confirmed", "fetched", "temporary", "error", "retries")
        }


class Sync(HassCastEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, screen):
        super().__init__(coordinator, screen, "sync", "Sincronización", "mdi:sync")

    @property
    def native_value(self):
        return self.status.get("sync")

    @property
    def extra_state_attributes(self):
        return {
            k: self.status.get(k)
            for k in ("offset_ms", "reference", "peers", "countdown", "confirmed")
        }


class LastError(HassCastEntity, SensorEntity):
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator, screen):
        super().__init__(
            coordinator,
            screen,
            "last_error",
            "Último error",
            "mdi:alert-circle-outline",
        )

    @property
    def native_value(self):
        return (self.status.get("last_error") or {}).get("detail", "Sin errores")

    @property
    def extra_state_attributes(self):
        error = self.status.get("last_error")
        return {
            "at": datetime.fromtimestamp(error["at"], UTC).isoformat()
            if error
            else None,
            "retries": self.status.get("retries", 0),
            "current_error": self.status.get("error"),
        }


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities(
        [
            Count(entry.runtime_data, *row)
            for row in [
                ("screens", "Pantallas", "mdi:monitor"),
                ("lists", "Playlists", "mdi:playlist-play"),
                ("images", "Imágenes", "mdi:image-multiple"),
            ]
        ]
    )
    add_screens(entry, async_add_entities, Image)
    add_screens(entry, async_add_entities, Sync)
    add_screens(entry, async_add_entities, LastError)
