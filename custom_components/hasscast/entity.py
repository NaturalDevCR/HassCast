"""A single device for the app plus one device per explicitly assigned screen."""

from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import DOMAIN


class HassCastEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, screen, key, name, icon=None):
        super().__init__(coordinator)
        self.screen = screen
        self._attr_name = name
        self._attr_icon = icon
        uid = coordinator.config_entry.entry_id
        device = uid if not screen else f"{uid}:{screen}"
        self._attr_unique_id = f"{device}:{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device)},
            name="HassCast"
            if not screen
            else "HassCast " + self.data["screens"][screen]["name"],
            manufacturer="HassCast",
            model=("Google TV" if self.television else "Google Cast")
            if screen
            else "HassCast App",
            via_device=(DOMAIN, uid) if screen else None,
        )

    @property
    def data(self):
        return self.coordinator.data

    @property
    def television(self):
        # Apps older than 0.6.0 only know Cast screens.
        return self.data.get("kinds", {}).get(self.screen) == "tv"

    @property
    def status(self):
        return self.data["status"].get(self.screen, {})

    @property
    def available(self):
        return super().available and (
            not self.screen or self.screen in self.data["screens"]
        )

    async def send(self, action, **options):
        await self.coordinator.command(
            action, [self.screen] if self.screen else [], **options
        )


@callback
def add_screens(entry, async_add_entities, entity_cls):
    coordinator = entry.runtime_data
    known = set()

    @callback
    def update():
        new = coordinator.data["screens"].keys() - known
        if new:
            known.update(new)
            async_add_entities([entity_cls(coordinator, e) for e in sorted(new)])

    entry.async_on_unload(coordinator.async_add_listener(update))
    update()
