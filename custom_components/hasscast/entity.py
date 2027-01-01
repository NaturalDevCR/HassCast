"""A single device for the app plus one device per explicitly assigned screen."""

from homeassistant.core import callback
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .coordinator import DOMAIN


class HassCastEntity(CoordinatorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, screen, key, icon=None):
        super().__init__(coordinator)
        self.screen = screen
        self._attr_translation_key = key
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
            model="Google TV" if screen else "HassCast App",
            via_device=(DOMAIN, uid) if screen else None,
        )

    @property
    def data(self):
        return self.coordinator.data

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
def adopt(hass, entry, data):
    """A television takes over the entities of the Cast screen that it replaces.

    Automations and dashboards keep their entity IDs. Return whether any changed.
    """
    entities = entity_registry.async_get(hass)
    devices = device_registry.async_get(hass)
    found = entity_registry.async_entries_for_config_entry(entities, entry.entry_id)
    changed = False
    for screen, row in data["screens"].items():
        old = row.get("replaces")
        if not old:
            continue
        before, after = f"{entry.entry_id}:{old}", f"{entry.entry_id}:{screen}"
        rows = [e for e in found if e.unique_id.startswith(before + ":")]
        if not rows:
            continue
        for new in [e for e in found if e.unique_id.startswith(after + ":")]:
            entities.async_remove(new.entity_id)
        for e in rows:
            entities.async_update_entity(
                e.entity_id, new_unique_id=after + e.unique_id.removeprefix(before)
            )
        for device in device_registry.async_entries_for_config_entry(
            devices, entry.entry_id
        ):
            if (DOMAIN, after) in device.identifiers:
                devices.async_remove_device(device.id)
            elif (DOMAIN, before) in device.identifiers:
                devices.async_update_device(
                    device.id, new_identifiers={(DOMAIN, after)}, model="Google TV"
                )
        changed = True
    return changed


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
