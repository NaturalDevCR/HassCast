"""HassCast state and authenticated commands. Credentials stay in memory."""

import asyncio
import json
import logging
import re
from datetime import timedelta

from aiohasupervisor import SupervisorError
from aiohttp import ClientError, ClientTimeout
from homeassistant.components.hassio.handler import get_supervisor_client
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

DOMAIN = "hasscast"
LOGGER = logging.getLogger(__name__)


class Client:
    def __init__(self, hass, slug=None):
        self.hass = hass
        self.slug = slug
        self.host = None
        self.token = None
        self.lock = asyncio.Lock()

    async def discover(self):
        try:
            rows = await get_supervisor_client(self.hass).discovery.list()
        except (KeyError, SupervisorError, ClientError, TimeoutError) as exc:
            raise UpdateFailed("Supervisor did not answer.") from exc
        for row in rows:
            if row.service != DOMAIN or (self.slug and self.slug != row.addon):
                continue
            host = row.config.get("host", "")
            token = row.config.get("token")
            if (
                not isinstance(host, str)
                or not re.fullmatch("[a-zA-Z0-9-]+", host)
                or not isinstance(token, str)
                or len(token) < 32
            ):
                continue
            self.slug = row.addon
            self.host = host
            self.token = token
            return
        raise UpdateFailed("Start the HassCast app in Supervisor.")

    async def request(self, body=None, path=None, timeout=32):
        path = path or ("state" if body is None else "control")
        # Preparing media may take long. Other requests go on meanwhile.
        for attempt in range(2):
            async with self.lock:
                if not self.host:
                    await self.discover()
                host, token = self.host, self.token
            try:
                async with async_get_clientsession(self.hass).request(
                    "GET" if body is None else "POST",
                    f"http://{host}:8100/{path}",
                    json=body,
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept-Language": self.hass.config.language,
                    },
                    timeout=ClientTimeout(total=timeout if body else 6),
                    allow_redirects=False,
                ) as response:
                    if response.status == 401 and not attempt:
                        # Only retry a rejected credential, never a timed-out command.
                        self.host = None
                        continue
                    if response.status == 400:
                        raise ServiceValidationError((await response.json())["error"])
                    if path.startswith("picture/"):
                        # It may have left the library a moment ago.
                        return await response.read() if response.status == 200 else None
                    response.raise_for_status()
                    data = await response.json()
                    if path == "library":
                        return data
                    if not isinstance(data, dict) or data.get("api") != 1:
                        raise UpdateFailed(
                            "This version of HassCast is not compatible."
                        )
                    return data
            except (ClientError, TimeoutError, ValueError) as exc:
                self.host = None
                raise UpdateFailed("The HassCast app does not answer.") from exc
        raise UpdateFailed("HassCast rejected the connection.")


class Coordinator(DataUpdateCoordinator):
    def __init__(self, hass, entry):
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=timedelta(seconds=5),
            always_update=False,
        )
        self.client = Client(hass, entry.data["slug"])
        self.batches = {}

    async def _async_update_data(self):
        return await self.client.request()

    async def picture(self, item, kind):
        """A JPEG of an item or playlist, or None when there is not any."""
        if not item or not self.data.get("pictures"):
            return None
        try:
            return await self.client.request(path=f"picture/{item}/{kind}")
        except UpdateFailed:
            return None

    async def together(self, action, screen, **options):
        """Home Assistant asks one entity at a time. Start all the screens at once."""
        key = json.dumps([action, options], sort_keys=True, default=str)
        if key not in self.batches:
            targets = []

            async def send():
                await asyncio.sleep(0.15)
                del self.batches[key]
                await self.command(action, sorted(targets), **options)

            self.batches[key] = targets, self.hass.async_create_task(send())
        targets, task = self.batches[key]
        targets.append(screen)
        await asyncio.shield(task)

    async def command(self, action, targets, **options):
        try:
            data = await self.client.request(
                {"command": action, "targets": targets, **options}
            )
        except UpdateFailed as exc:
            raise HomeAssistantError(str(exc)) from exc
        self.async_set_updated_data(data)
        errors = [
            data["status"][e]["error"] for e in targets if data["status"][e]["error"]
        ]
        silent = ("select", "suspend", "volume", "identify", "text", "clear_text")
        if errors and action not in silent:
            raise HomeAssistantError(" · ".join(dict.fromkeys(errors)))

    def resolve(self, key, name):
        catalog = self.data[key]
        if name in catalog:
            return name
        matches = [i for i, n in catalog.items() if n == name]
        if len(matches) != 1:
            raise ServiceValidationError(
                "Unknown or repeated name. Use the HassCast ID."
            )
        return matches[0]
