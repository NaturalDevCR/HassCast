"""Find the content of a request, and list what a screen can show."""

from pathlib import Path

from homeassistant.components import media_source
from homeassistant.components.media_player import BrowseMedia, MediaClass
from homeassistant.components.media_player.browse_media import (
    async_process_play_media_url,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

MEDIA = Path("/media")
PLAYLIST = "hasscast/playlist/"
ITEM = "hasscast/item/"
STREAMS = ("mpegurl", "dash+xml")


def streams(mime, url=""):
    return any(s in (mime or "").lower() for s in STREAMS) or url.split("?")[
        0
    ].endswith((".m3u8", ".mpd"))


async def origin(hass, media_id, mime, entity_id):
    """Where the HassCast app reads the content: its library, a file or an address."""
    if media_id.startswith(ITEM):
        return {"item": media_id.removeprefix(ITEM)}
    url = media_id
    if media_source.is_media_source_id(media_id):
        try:
            found = await media_source.async_resolve_media(hass, media_id, entity_id)
        except media_source.Unresolvable as exc:
            raise HomeAssistantError(f"HassCast cannot show this media: {exc}") from exc
        mime = found.mime_type
        if found.path and Path(found.path).is_relative_to(MEDIA):
            return {"path": str(Path(found.path).relative_to(MEDIA))}
        url = found.url
    if mime and mime.startswith("multipart/"):
        raise ServiceValidationError(
            "This camera has no HLS stream, so a television cannot open it."
        )
    if not url.startswith(("/", "http://", "https://")):
        raise ServiceValidationError("Use a media source, a path or an http address.")
    # The television opens streams itself. The app reads everything else.
    live = streams(mime, url)
    return {
        "url": async_process_play_media_url(hass, url, for_supervisor_network=not live),
        "mime": mime if live else "",
    }


def folder(title, media_id, children=None):
    return BrowseMedia(
        media_class=MediaClass.DIRECTORY,
        media_content_id=media_id,
        media_content_type="hasscast",
        title=title,
        can_play=False,
        can_expand=True,
        children=children,
    )


def leaf(title, media_id, media_class, thumbnail):
    return BrowseMedia(
        media_class=media_class,
        media_content_id=media_id,
        media_content_type="hasscast",
        title=title,
        can_play=True,
        can_expand=False,
        thumbnail=thumbnail(media_id),
    )


async def browse(hass, data, media_id, thumbnail):
    if media_id == PLAYLIST:
        rows = sorted(data["lists"].items(), key=lambda r: r[1].lower())
        return folder(
            "Playlists",
            PLAYLIST,
            [leaf(n, PLAYLIST + i, MediaClass.PLAYLIST, thumbnail) for i, n in rows],
        )
    if media_id == ITEM:
        rows = sorted(data["images"].items(), key=lambda r: r[1].lower())
        videos = data.get("videos", [])
        return folder(
            "HassCast",
            ITEM,
            [
                leaf(
                    n,
                    ITEM + i,
                    MediaClass.VIDEO if i in videos else MediaClass.IMAGE,
                    thumbnail,
                )
                for i, n in rows
            ],
        )

    def suitable(item):
        kind = item.media_content_type or ""
        return kind.startswith(("image/", "video/")) or streams(kind)

    found = await media_source.async_browse_media(
        hass, media_id, content_filter=suitable
    )
    if media_id:
        return found
    return folder(
        "HassCast",
        "",
        [
            folder("Playlists", PLAYLIST),
            folder("HassCast", ITEM),
            *(found.children or []),
        ],
    )
