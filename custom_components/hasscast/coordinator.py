"""HassCast state and authenticated commands. Credentials stay in memory."""

import asyncio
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
            raise UpdateFailed("No se pudo consultar Supervisor.") from exc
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
        raise UpdateFailed("Inicia la app HassCast 0.3.0 o posterior en Supervisor.")

    async def request(self, body=None):
        async with self.lock:
            for attempt in range(2):
                if not self.host:
                    await self.discover()
                try:
                    path = "state" if body is None else "control"
                    async with async_get_clientsession(self.hass).request(
                        "GET" if body is None else "POST",
                        f"http://{self.host}:8100/{path}",
                        json=body,
                        headers={"Authorization": f"Bearer {self.token}"},
                        timeout=ClientTimeout(total=32 if body else 6),
                        allow_redirects=False,
                    ) as response:
                        if response.status == 401 and not attempt:
                            # Only retry a rejected credential, never a timed-out command.
                            self.host = None
                            continue
                        if response.status == 400:
                            raise ServiceValidationError(
                                (await response.json())["error"]
                            )
                        response.raise_for_status()
                        data = await response.json()
                        if not isinstance(data, dict) or data.get("api") != 1:
                            raise UpdateFailed("Versión de HassCast incompatible.")
                        return data
                except (ClientError, TimeoutError, ValueError) as exc:
                    self.host = None
                    raise UpdateFailed("La app HassCast no responde.") from exc
        raise UpdateFailed("No se pudo autenticar con HassCast.")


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

    async def _async_update_data(self):
        return await self.client.request()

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
        if errors and action not in ("select", "suspend"):
            raise HomeAssistantError(" · ".join(dict.fromkeys(errors)))

    def resolve(self, key, name):
        catalog = self.data[key]
        if name in catalog:
            return name
        matches = [i for i, n in catalog.items() if n == name]
        if len(matches) != 1:
            raise ServiceValidationError(
                "Nombre desconocido o repetido. Usa el ID de HassCast."
            )
        return matches[0]
