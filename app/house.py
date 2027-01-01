"""Home Assistant through the Supervisor proxy, and the Player contract."""

import ipaddress
import json
from typing import Protocol


class Player(Protocol):
    async def timezone(self): ...
    async def local_ip(self): ...
    async def discover(self): ...
    async def state(self, entity): ...
    async def show(self, entity, url): ...
    async def stop(self, entity): ...


class HomeAssistant:
    def __init__(self, http):
        self.http = http

    async def api(self, path, data=None):
        async with self.http.request(
            "POST" if data else "GET",
            "http://supervisor/" + path,
            json=data,
            allow_redirects=False,
        ) as response:
            response.raise_for_status()
            return json.loads(await response.text())

    async def timezone(self):
        return (await self.api("core/api/config"))["time_zone"]

    async def local_ip(self):
        net = await self.api("network/info")
        for interface in net["data"]["interfaces"]:
            if interface["primary"]:
                ip = (interface.get("ipv4") or {}).get("address") or []
                if ip:
                    return str(ipaddress.IPv4Interface(ip[0]).ip)
        return ""


def television(screen):
    """Screens from earlier versions used Google Cast. They only wait for a pairing."""
    return screen.startswith("tv:")


def private_host(value):
    if not value:
        return ""
    addr = ipaddress.IPv4Address(value)
    if not any(
        addr in ipaddress.IPv4Network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("Enter an IPv4 address of your private network.")
    return str(addr)
