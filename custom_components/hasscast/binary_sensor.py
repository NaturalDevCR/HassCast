from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)

from .entity import HassCastEntity, add_screens


class Connection(HassCastEntity, BinarySensorEntity):
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    def __init__(self, coordinator, screen=None):
        super().__init__(
            coordinator, screen, "connection", "Conectado" if screen else "Conexión"
        )

    @property
    def available(self):
        return not self.screen or super().available

    @property
    def is_on(self):
        if not self.screen:
            return self.coordinator.last_update_success
        return self.data["cast"].get(self.screen) not in (
            None,
            "unknown",
            "unavailable",
        )


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Connection(entry.runtime_data)])
    add_screens(entry, async_add_entities, Connection)
