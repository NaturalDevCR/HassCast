from homeassistant.components.switch import SwitchEntity

from .entity import HassCastEntity, add_screens


class Schedule(HassCastEntity, SwitchEntity):
    def __init__(self, coordinator, screen=None):
        super().__init__(
            coordinator, screen, "schedule", "Programación", "mdi:calendar-clock"
        )

    @property
    def is_on(self):
        return self.data["automatic"] and self.screen not in self.data["holds"]

    async def async_turn_on(self, **kwargs):
        if self.screen:
            await self.send("auto")
        else:
            await self.send("automatic", enabled=True)

    async def async_turn_off(self, **kwargs):
        if self.screen:
            await self.send("suspend")
        else:
            await self.send("automatic", enabled=False)


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([Schedule(entry.runtime_data)])
    add_screens(entry, async_add_entities, Schedule)
