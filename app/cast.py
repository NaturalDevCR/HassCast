"""Google Cast via the Home Assistant proxy. No tokens in player URLs."""

import ipaddress
import json
import re
from typing import Protocol

# Shown by Home Assistant when media_player.turn_on targets a Cast device.
SPLASH = "https://www.home-assistant.io/images/cast/splash.png"


class Player(Protocol):
    async def timezone(self): ...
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

    async def discover(self):
        ids = await self.api(
            "core/api/template",
            {
                "template": "{{ integration_entities('cast') | select('match','^media_player[.]') | list | to_json }}"
            },
        )
        return [e for e in ids if re.fullmatch(r"media_player\.[a-z0-9_]+", e)]

    async def state(self, entity):
        row = await self.api("core/api/states/" + entity)
        a = row["attributes"]
        return dict(
            state=row["state"],
            name=a.get("friendly_name", entity),
            app=a.get("app_id"),
            content=a.get("media_content_id") or "",
        )

    async def show(self, entity, url):
        live = url.endswith(".m3u8")
        await self.api(
            "core/api/services/media_player/play_media",
            {
                "entity_id": entity,
                "media_content_type": "application/vnd.apple.mpegurl"
                if live
                else "image/jpeg",
                **({"extra": {"stream_type": "LIVE"}} if live else {}),
                "media_content_id": url,
            },
        )

    async def stop(self, entity):
        await self.api(
            "core/api/services/media_player/media_stop", {"entity_id": entity}
        )


def television(entity):
    """Google TV screens use their own id. Cast screens use the HA entity id."""
    return entity.startswith("tv:")


def private_host(value):
    if not value:
        return ""
    addr = ipaddress.IPv4Address(value)
    if not any(
        addr in ipaddress.IPv4Network(net)
        for net in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")
    ):
        raise ValueError("Introduce una IPv4 de tu red privada.")
    return str(addr)


def owned(state, urls):
    return bool(
        state["content"]
        and state["content"] in urls
        and state["app"] in (None, "CC1AD845")
    )


def busy(state, urls):
    if owned(state, urls) or owned(state, {SPLASH}):
        return False
    return bool(
        state["state"] not in ("idle", "off")
        or state["content"]
        or state["app"] not in (None, "E8C28D3C", "CC1AD845")
    )
