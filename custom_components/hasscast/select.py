from homeassistant.components.select import SelectEntity

from .entity import HassCastEntity, add_screens


class Playlist(HassCastEntity, SelectEntity):
    def __init__(self, coordinator, screen):
        super().__init__(
            coordinator, screen, "playlist", "Playlist", "mdi:playlist-play"
        )

    @property
    def choices(self):
        lists = self.data["lists"]
        names = list(lists.values())
        return {
            i: name if names.count(name) == 1 else f"{name} [{i}]"
            for i, name in lists.items()
        }

    @property
    def options(self):
        return list(self.choices.values())

    @property
    def current_option(self):
        return self.choices.get(
            self.data["screens"].get(self.screen, {}).get("playlist")
        )

    async def async_select_option(self, option):
        pid = next(i for i, n in self.choices.items() if n == option)
        await self.send("select", playlist=pid)


async def async_setup_entry(hass, entry, async_add_entities):
    add_screens(entry, async_add_entities, Playlist)
