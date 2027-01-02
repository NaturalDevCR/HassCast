# HassCast for Home Assistant

The HassCast app manages the library, the playlists, the schedule and the screens. This custom integration controls it from automations, dashboards and actions. It needs Home Assistant OS with Core 2026.12.0 or later. Media playback and `hasscast.import_media` need the HassCast app 0.7.0 or later. Pictures on the cards and in the media browser need 0.8.0. Volume, `identify`, `show_text` and `clear_text` need 0.9.0 and version 1.2.0 of the app on the TV.

## Install with HACS

1. [Install the HassCast app](../README.md#install) in Supervisor and check that it is running.
2. In HACS, open **Custom repositories** and add `https://github.com/NaturalDevCR/HassCast` as an **Integration**. Download HassCast and restart Core when asked.
3. In **Settings → Devices & services**, confirm the HassCast card, or press **Add integration → HassCast**. You do not enter an address or copy a token.
4. Check that the connection sensor is on. Add screens in the app when you are ready. New entities appear within about five seconds. Discovery and status checks never start playback.

Keep both parts up to date. If they do not connect, check that the app is running and its version, then open the setup of the integration again. Port 8100 is internal to Supervisor and needs a key that changes at each start. Do not publish it. The integration renews the connection by itself.

## Entities

Names follow the language of Home Assistant. The examples are from a new installation in English. Entities from an earlier version keep their IDs, so use the ones that your Home Assistant shows.

| General entity | Use |
|---|---|
| `binary_sensor.hasscast_connected` | Connection between Core and the app |
| `sensor.hasscast_screens` | Number of screens |
| `sensor.hasscast_playlists` | Number of playlists |
| `sensor.hasscast_images_and_videos` | Number of items in the library |
| `switch.hasscast_schedule` | General switch of the schedule. Turning it on may start a presentation |

For example, a screen called Reception creates these entities.

| Entity of a screen | Use |
|---|---|
| `media_player.hasscast_reception` | Play, pause, stop, change the item, browse and play media |
| `select.hasscast_reception_playlist` | Save the playlist for the next manual start. It does not start or interrupt playback |
| `sensor.hasscast_reception_now_showing` | Expected content. The attributes `confirmed`, `fetched`, `temporary`, `retries` and `error` help with diagnosis |
| `sensor.hasscast_reception_synchronization` | Synchronization state, with `offset_ms`, `reference`, `peers`, `countdown` and `confirmed` |
| `sensor.hasscast_reception_last_error` | Last recorded message, with its UTC time in `at`, the present error in `current_error` and the retries in `retries` |
| `binary_sensor.hasscast_reception_connected` | Connection of the app on the TV. It does not tell whether the physical panel is on |
| `switch.hasscast_reception_schedule` | Suspend or resume the schedule of that screen. Turning it on needs the general schedule on |

The synchronization sensor can be `stopped`, `solo`, `temporary`, `live`, `waiting`, `order`, `paused`, `offset`, `aligned` or `confirmed`. Use `offset` to detect differences over 250 ms. The last error is historical. Use its `current_error` attribute to detect a present failure.

The entities of a deleted screen become unavailable. When a Google TV takes over a screen that used Google Cast, it keeps the same entities.

## Play media

Each `media_player.hasscast_*` supports `media_player.play_media` and the media browser.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.hasscast_reception
data:
  media:
    media_content_id: media-source://media_source/local/promos/summer.mkv
    media_content_type: video/x-matroska
  extra:
    loop: true
    duration: 600
    sound: false
```

| `media_content_id` | How it reaches the TV |
|---|---|
| `hasscast/playlist/<id>` | Starts that playlist, as in the panel |
| `hasscast/item/<id>` | An image or video of the library |
| `media-source://media_source/local/…` | The app reads the file from `/media` |
| Another media source | The app downloads the file from Home Assistant |
| `http://` or `https://` address of a file | The app downloads it |
| HLS or DASH stream, or a camera with HLS | The TV opens the address itself |

| Option in `extra` | Default |
|---|---|
| `loop` | `false` |
| `duration`, 5 to 86400 seconds | 60 for images. Videos play to the end. With `loop` or a live stream, until stopped |
| `sound` | `true` |
| `transition`: `cut`, `fade`, `slide`, `wipe`, `zoom` | `fade` |
| `title` | The name of the file |

- The screen returns to its earlier playlist or schedule at the end, or with `hasscast.next`. Content sent later replaces it.
- With several targets in one action, the screens start together.
- If the TV supports the format, playback starts once the file is ready. Otherwise the app converts it first, the state is `buffering` and playback starts later. H.264 video of up to 1080p in MP4 never needs a conversion.
- `media_content_id` repeats the ID that was sent, so a script can recognize its own content. `media_title`, `media_duration` and the position are available too.
- The picture of the entity is the content on screen. For a video, it is its first frame. Streams and the countdown have none.
- Cameras that only offer WebRTC or MJPEG, and protected services such as Netflix, do not work.

### Save to the library

`hasscast.import_media` keeps a copy in the library. The response has the `id` of the new item and `ready`, which is false while a video is being prepared. With `playlist`, the item joins that playlist when it is ready.

```yaml
action: hasscast.import_media
data:
  media:
    media_content_id: media-source://media_source/local/promos/summer.mkv
    media_content_type: video/x-matroska
  name: Summer
  category: Promotions
  playlist: Welcome
response_variable: saved
```

### Cinema Studio

`cinema_studio.select_next_clip` returns a media source that HassCast plays as it is.

```yaml
- action: cinema_studio.select_next_clip
  response_variable: clip
- action: media_player.play_media
  target:
    entity_id: media_player.hasscast_reception
  data:
    media:
      media_content_id: "{{ clip.media_content_id }}"
      media_content_type: "{{ clip.media_content_type }}"
```

## Actions

Use the **HassCast** players as targets. Select several in one action to send a single group command. Actions that play content change what the TV shows.

| Action | Use |
|---|---|
| `hasscast.catalog` | Names and IDs of playlists and items. Returns data, needs an administrator and has no targets |
| `hasscast.play_playlist` | Assign and start the `playlist` |
| `hasscast.pause`, `hasscast.resume`, `hasscast.stop` | Pause, continue or stop |
| `hasscast.next`, `hasscast.previous`, `hasscast.restart` | Move forward, back or to the beginning |
| `hasscast.sync_group` | Align two or more screens that play the same playlist. The reference is the first entity in alphabetical order |
| `hasscast.show_image` | Show an `image` of the library for `duration` seconds, 5 to 86400, 60 by default |
| `hasscast.import_media` | Save media to the library |
| `hasscast.countdown` | Start the New Year animation now, with the settings saved in the app |
| `hasscast.end_countdown` | End it before the automatic return, two minutes after midnight. Select only screens with an active countdown |
| `hasscast.identify` | Show the name of each screen on its TV for 10 seconds |
| `hasscast.show_text`, `hasscast.clear_text` | Put a [text over the presentation](#text-over-the-presentation) or remove it |
| `media_player.volume_set` | Volume of the videos of the screen, below the volume of the TV |
| `hasscast.resume_schedule` | Return to the general schedule. Without a matching schedule, the presentation stops |

Read the IDs from the keys of `catalog.playlists` and `catalog.images`:

```yaml
action: hasscast.catalog
response_variable: catalog
```

Start a playlist on two screens with its ID or its exact, unique name. Repeated names need the ID.

```yaml
action: hasscast.play_playlist
target:
  entity_id:
    - media_player.hasscast_reception
    - media_player.hasscast_lobby
data:
  playlist: Welcome
```

Show a notice that is already in the library:

```yaml
action: hasscast.show_image
target:
  entity_id: media_player.hasscast_reception
data:
  image: Notice
  duration: 90
```

At the end, the screen returns to the current point of the earlier manual presentation, with its pause, or to the current schedule. If there is none, it stops. Starting or stopping by hand cancels the return and suspends the schedule of the targets if it was active. Temporary content does not survive a restart of the app.

Return to the schedule after a manual action, with the general schedule on:

```yaml
action: hasscast.resume_schedule
target:
  entity_id: media_player.hasscast_reception
```

### Text over the presentation

The text does not interrupt or replace what plays. Each screen has one text, and a new one replaces it.

```yaml
action: hasscast.show_text
target:
  entity_id: media_player.hasscast_reception
data:
  text: We close at 6 PM today
  style: ticker
  position: bottom
  duration: 600
```

`style` is `message` by default, `ticker` for a line that moves, or `clock` for the time of Home Assistant with an optional text. `position` is `top` or `bottom`. Without `duration`, from 5 to 86400 seconds, the text stays until `hasscast.clear_text`. Texts do not survive a restart of the app.
