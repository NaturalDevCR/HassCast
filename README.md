# HassCast

Local digital signage for Home Assistant OS and Google TV. Manage images, videos and playlists from a panel inside Home Assistant, in English or Spanish, and choose one or more TVs. Each screen can have its own playlist or share a presentation with others.

[Add the repository to Home Assistant](https://my.home-assistant.io/redirect/supervisor_addon/?repository_url=https%3A%2F%2Fgithub.com%2FNaturalDevCR%2FHassCast)

![The HassCast panel](docs/panel.png)

## Install

1. Open **Settings → Apps → App store → ⋮ → Repositories** and add `https://github.com/NaturalDevCR/HassCast`.
2. Find HassCast, install it, start it and turn on **Show in sidebar**. The installation builds the container on your server and needs Internet access. amd64 and aarch64 are supported.
3. Install the HassCast app on each Google TV and add it from **Screens → Add Google TV**.
4. Follow the [guide to use, network and updates](app/DOCS.md). The first start has no screens.

## Integration for automations

In HACS, add this same repository as an **Integration** and download HassCast. In **Settings → Devices & services**, confirm the discovered integration or add HassCast. It needs Home Assistant Core 2026.12 or later and the HassCast app on Home Assistant OS.

Each screen is a `media_player`. Any automation, script or app of Home Assistant can send it images, videos and streams with `media_player.play_media`, from local media, other media sources, a web address or a camera with HLS.

[Installation, entities, actions and automation examples](docs/integration.md)

## Videos

Upload videos or import them from the media folder of Home Assistant. HassCast accepts MP4, MOV, MKV, WebM, AVI, MPEG, WMV and more, up to 4 GB each. It converts what a TV cannot play and keeps 4K for the TVs that support it. In a playlist, each video plays once or loops for the time you choose. See the [video guide](app/DOCS.md#videos).

## New Year and monitoring

In **New Year**, choose the time zone, the language, the background and the greeting. **Simulate midnight** plays the animation only in the panel. **Schedule start** takes a date, a time and one or more TVs for a single start that you can edit or cancel. See the [New Year guide](app/DOCS.md#new-year). The app creates a silent HLS video on your server with FFmpeg and H.264. It uses the fonts [Cinzel](app/fonts/Cinzel-OFL.txt) and [Montserrat](app/fonts/Montserrat-OFL.txt) under the SIL Open Font License.

![New Year preview](docs/countdown.png)

**Monitoring** shows the local history of each screen and the offsets between screens that share a playlist. See the [diagnosis guide](app/DOCS.md#monitoring).

## Google TV app

The source is in [`android/`](android/). It plays the presentations with the transition of each playlist, follows the clock of the server, and lets the remote control that TV within the permissions set in the panel. Without the server, it repeats the last playlist. See the [guide](app/DOCS.md#google-tv) and the [privacy policy](docs/privacidad.md).

Google Cast is no longer used since version 0.7.0. Screens configured with Cast [move to the app](app/DOCS.md#move-from-google-cast) without losing their playlist, group or schedules.

## How it works

The Python backend uses aiohttp, SQLite, Pillow and FFmpeg. The HTML, CSS and JavaScript panel communicates over HTTP and WebSocket through [Ingress](https://contributors.home-assistant.io/apps/guides/ingress/). The app uses the [Home Assistant API through Supervisor](https://contributors.home-assistant.io/apps/guides/communication/) for the time zone and the local address. The [Lucide](https://lucide.dev/) icons are included with their [license](app/LUCIDE-LICENSE).

The server is the only authority on time and content. Each TV keeps a WebSocket open, receives the current and the next item, downloads them ahead and reports what it really shows. A TV that reconnects joins the presentation at its current point. Screens that share a playlist start each item almost together, but frames are not matched between TVs.

HassCast works on the local network and uses no paid or cloud services.

## Scope

HassCast includes a library with categories, looping playlists, previews, groups, weekly, seasonal and dated schedules, priorities, default playlists, temporary content, synchronization and automatic recovery. Scheduling starts turned off. Read the [guide to schedules and recovery](app/DOCS.md#weekly-schedule) before turning it on.

![Sample schedule with simulated TVs](docs/schedule.png)

It does not play protected services such as YouTube or Netflix, and it does not turn TVs on or off.

## Development

With Python 3.13 and Docker, run from the root of the repository:

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r app/requirements.txt pytest pytest-asyncio pytest-aiohttp playwright ruff
playwright install chromium
pytest -q
ruff check app custom_components tests
tests/core_smoke.sh
docker build -t hasscast:local app
```

The tests use simulated TVs. With Chrome installed you can run `CHROME_CHANNEL=chrome pytest -q` instead of installing Chromium. The real app needs Supervisor. The Ingress server only accepts the internal address of Supervisor. The panel and its management API are never published on the media port. That port accepts Google TVs paired with a code, and each one can only control its own screen.

Texts in the source are English. Spanish lives in [`app/static/es.json`](app/static/es.json) for the panel and the server, in `custom_components/hasscast/translations` for the integration and in `android/app/src/main/res/values-es` for the TV app. A test fails when a text has no translation.

The Google TV app needs Android Studio or the Android SDK with platform 37. From `android/`:

```sh
./gradlew testDebugUnitTest lintDebug assembleDebug
python tools/server.py
```

`tools/server.py` runs the real server with sample images to try the app without Home Assistant. In the emulator, enter the address `10.0.2.2`. `tools/sign.sh` creates the upload key the first time and builds the signed bundle. The key and `android/keystore.properties` are not part of the repository.

The Core test starts Home Assistant 2026.12.3 in a container without network access. It simulates Supervisor discovery and the TVs, and uses the HTTP API of the app and the real services of Core.
