# Videos and external content in HassCast · Design

Status: approved by the owner on January 1, 2027. Both deliveries were built together as HassCast 0.7.0. The section [Changes while building](#changes-while-building) lists the differences.

## Goal

Show videos, also in 4K, in the same playlists as images, with an optional loop. Let Home Assistant send HassCast content from other sources, such as local storage, a URL from another app or a camera.

### Requested by the owner

| Topic | Requirement |
| --- | --- |
| Formats | Accept more formats, not only MP4 |
| Resolution | Support 4K |
| Loop | Choose whether a video repeats |
| Source | Send content from Home Assistant programmatically |

### Proposed and approved

| Topic | Proposal |
| --- | --- |
| Formats that the TV cannot play | Convert them in the background |
| Size | Up to 4 GB per file, without a length limit. 2 GB of the disk stay free |
| Synchronization | Almost simultaneous start, without matching frames between TVs |
| Backups | Exclude the video files |
| Sound | Muted by default in playlists. On when sending from Home Assistant |
| Cast screens | Removed first, as already decided. Videos are only for Google TV |

### Outside this design

YouTube, Netflix and DRM content, direct RTSP, editing or trimming videos, subtitles, volume control for each screen, several contents at once on a screen, and exact synchronization.

## Chosen approach

The server prepares each video once and remains the authority on time. The TV downloads the file, keeps it and repeats it by itself.

Rejected alternatives:

- **A continuous HLS stream, like the countdown.** It matches the TVs, but it encodes without stopping, rules out 4K on modest servers and always depends on the network.
- **The TV always opens the source.** It needs no conversion, but fails with unsupported formats, internal addresses and local certificates. It is only used for live streams.

## Library

A video is one more item of the library. It keeps its row in `images`, with the first frame as its picture in the three sizes, so thumbnails, playlists and transitions work unchanged. The new table `videos` keeps the rest. The files go to `/data/media`, outside the database. Existing data does not change.

### Accepted inputs

- Video: MP4, M4V, MOV, MKV, WebM, AVI, MPEG, TS, 3GP, WMV and animated GIF. Codecs H.264, HEVC, VP8, VP9, AV1, MPEG-2, MPEG-4 and ProRes. The included FFmpeg already decodes them.
- Image: AVIF and HEIC join JPG, PNG and WebP. HEIC needs the `pillow-heif` package.

The content of the file decides the type, not its extension.

### Preparation

A queue with one job at a time, low priority and a pause during the countdown. The panel shows progress, errors and a cancel option. An unfinished video cannot be added to a playlist.

| Version | Content | When |
| --- | --- | --- |
| `original` | The same video without encoding, in MP4 with fast start, up to 4K | The codec is H.264, HEVC, VP9 or AV1 |
| `compatible` | 8-bit H.264 up to 1080p, 60 fps, AAC audio. HDR becomes standard color | The original is not already equivalent |

Copying without encoding takes seconds. Encoding may take several times the length of the video on a modest server. The server never encodes in 4K. A 4K video in ProRes or another codec without an `original` version is shown in 1080p, and the panel says so.

### Upload

The panel sends the file in parts of 8 MB, with progress and a retry for each part. It does not depend on the Ingress limit or keep the file in memory. Incomplete uploads are deleted after 24 hours.

**Add from Home Assistant** shows the folders of `/media`, mounted read-only, and imports a copy. Deleting the source does not affect the playlists. Network storage that Home Assistant mounts in `/media` appears too.

### Backups

`backup_exclude` leaves out the files of `/data/media`. The database is copied. After a restore on another device, the video appears with a **missing file** notice, its playlist shows the first frame, and **Replace** restores it without redoing anything. The documentation explains it.

## Loop and length

| Where | Option | Result |
| --- | --- | --- |
| Video in a playlist | **Once** (default) | Lasts the length of the video |
| Video in a playlist | **Loop for** | Repeats until the chosen time and is cut there |
| Playlist | **Repeat** (default) | Starts again, as now |
| Playlist | **Play once** | At the end, returns to the current schedule or stops |

A single video in a playlist that repeats loops continuously. If a schedule starts a playlist that plays once, its last item stays until the schedule ends: the image, the last frame or the looping video.

`Timeline` accepts decimal lengths. Each video takes its length plus a 0.5 s margin, during which the TV keeps the last frame. The end is not cut if it starts late. A continuous loop has no margin: the TV repeats without new orders. Images keep the minimum of 5 seconds. Videos may be shorter.

The engine also identifies each delivery by its position in the list, so the same video twice in a row plays twice.

## Google TV app (1.1.0)

- **Player.** Media3, already included, with `REPEAT_MODE_ONE` for loops. Video uses its own surface and can reach real 4K, unlike images.
- **Transitions.** Effects do not apply to the video surface. The app animates the first frame as an image and starts the video under it. The five transitions stay available.
- **Choice of version.** When it connects, the app reports the codecs and sizes it supports. The server sends `original` if the screen is set to 4K and the TV supports it. Otherwise it sends `compatible`. If `original` fails, the app asks for `compatible` without stopping the playlist.
- **Cache.** Keeps complete videos and deletes the least used. The limit is the lower of 4 GB and a quarter of the free space. What does not fit is read from the network.
- **Without a connection.** A stored loop continues. A playlist with several items stays on the current one, as now.
- **Remote.** Pause stops the video where it is. Left and right change the item.
- **Streams.** HLS, already present, and the DASH module of Media3.
- **Late start.** The order includes the position. A TV that reconnects joins at the current point.

### Protocol

The API stays at 1. `auth` adds `video` with the codecs and the size of each one. The `show` message keeps its form: its picture may carry a `video` field with the routes in order of preference, the position, the length, the loop and the sound. The next item carries it too, to be downloaded ahead. The TV answers with the present `state`, which adds `problem` if the video fails.

App 1.0.0 ignores that field and shows the first frame as a still picture for the length of the video. The panel marks that screen with a notice to update the app.

`GET /tv/video/{id}/{variant}` serves byte ranges with the same session token as the pictures, and only for content of the current session.

## Sending content from Home Assistant

The integration uses the standard mechanism. Each `media_player.hasscast_*` supports `media_player.play_media` and the media browser. Any automation, script, dashboard or app that uses the Home Assistant API can send content. HassCast opens no other port and creates no other password.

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

### Sources

| Source | How it reaches the TV |
| --- | --- |
| HassCast library: playlist, image or video | As when started in the panel |
| File in `/media` | The integration passes the path and the server reads it directly |
| Another media source of Home Assistant | The integration gets its URL and the server fetches it |
| `http` or `https` URL of a file, for example from another app | The server fetches it |
| HLS or DASH stream, including Home Assistant cameras with HLS | The TV opens it directly, because there is no file to prepare |

What is sent does not stay in the library. If the TV supports the format, it starts at once. If not, the server converts it, the entity shows `buffering` and it starts at the end. Temporary conversions are reused and take 5 GB at most.

### Options

| Option in `extra` | Default |
| --- | --- |
| `loop` | `false` |
| `duration`, in seconds | 60 for images. Videos, until they end. With `loop` or live, until stopped |
| `sound` | `true` |
| `transition` | `fade` |
| `title` | Name of the file |

At the end, the screen returns to its earlier playlist or schedule, with the temporary mechanism that `hasscast.show_image` already uses. Several screens in one action start together.

The new action `hasscast.import_media` saves the content to the library with `name` and `category`, and can add it to a playlist with `playlist`. It returns the identifier.

The entity adds position, duration, title and the `buffering` state. Present entities and actions do not change.

### Cinema Studio

Cinema Studio prepares clips, chooses them by season and collection, and returns in `cinema_studio.select_next_clip` a `media-source://` URI of an MP4 stored in `/media`. HassCast plays it without changes in Cinema Studio and without a copy of its library. The entity publishes in `media_content_id` the same URI that it received, so scripts that confirm playback by looking for `clip_id` in that attribute still work. A looping clip may last longer than Cinema Studio keeps its files: the TV continues with its cached copy.

### Security

- Only the integration, with its internal key, can send sources. The TV never proposes a URL.
- `http` and `https` are accepted. Addresses of the container itself and of the internal network of Supervisor are blocked, except Home Assistant. Every redirect is checked again.
- Paths are limited to `/media`, also after resolving symbolic links.
- URLs may carry keys. They are not written to the history, the log or the panel. For live streams, the TV does receive the full URL.
- FFmpeg handles untrusted files: it runs with the protocols limited to local files, without opening network addresses, with a time limit and a size limit.

## Panel

- **Library** accepts videos, shows length, size and progress, and plays a preview of the compatible version.
- **Playlists** offers **Once** or **Loop for**, and **Sound**, for each video. The playlist offers **Repeat** or **Play once**.
- **Settings** shows the space used by videos and the space available.

## Errors

| Case | Result |
| --- | --- |
| Damaged or unsupported file | The panel or the action returns the cause. Nothing is left halfway |
| Disk without space | Rejected before starting |
| The server restarts while converting | The job starts again |
| The video does not play on the TV | Tries the compatible version. If that fails too, shows the first frame and records the error |
| The URL stops answering | Tries for 30 s and returns to the earlier content |
| The camera only offers WebRTC | The action returns a clear error |

## Tests

- **Server:** small samples of each format created with FFmpeg, rotation, HDR, damaged files, upload in parts, full disk, restart, byte ranges and permissions.
- **Time:** decimal lengths, loop, single pass, pause, schedules and the same video twice in a row.
- **Compatibility:** app 1.0.0 receives still pictures, and data from 0.6.0 is kept.
- **Integration:** each source, several screens, return to the earlier content, paths outside `/media` and blocked addresses, against real Home Assistant Core.
- **App:** protocol, choice of version and cache on the JVM. Transitions and loop in the emulator.
- **Real TV:** 4K, sound, continuity of the loop and 24 hours in a row. The emulator does not prove 4K or the codecs of a TV.

## Risks

- 4K depends on the TV. One that does not support the codec shows 1080p.
- The conversion time on modest servers is not measured. It will be measured before publishing figures.
- A loop may show a very short pause when it restarts on some models.

## Changes while building

- There is one delivery instead of two: HassCast 0.7.0, integration 0.6.0 and TV app 1.1.0.
- The server downloads a file completely before showing it, instead of relaying it. Every TV then reads the same checked copy.
- The panel, the TV app and the integration are in English and Spanish, with a selector in the panel and in the TV app.
