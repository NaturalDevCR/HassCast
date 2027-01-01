# HassCast for Google TV · Design

Status: approved on 2027-01-01. Google Cast was removed later, in the [video design](2027-01-01-video-design.md).

## Goal

Publish on Google Play a native app for Google TV and Android TV that pairs with a HassCast installation on Home Assistant OS and works as one more screen. The present Google Cast mode stays the same. Both kinds of screen live together in the same playlists, schedules, groups and countdown.

Benefit over Cast: the app controls the picture, so it loads the next one ahead, changes without black frames or logos, and confirms what it really shows.

### Decisions

| Topic | Decision |
| --- | --- |
| Role on the TV | Player and local control of that same TV |
| Start | With the app open. Optional start with the TV, depending on the model |
| Publication | Google Play, existing organization account |
| Network | Local network only. No cloud, accounts, ads or analytics |
| Languages | Spanish and English |

### Outside version 1

The full panel on the TV, remote access from outside the LAN, strict kiosk mode, videos in the library, looping without a connection, automatic conversion of a Cast screen into a TV screen, and several HassCast installations for one TV.

## Chosen approach

The server remains the only authority on time and content. The TV keeps a WebSocket and follows orders.

Rejected alternatives:

- **Autonomous engine on the TV.** It could continue without a server, but it duplicates schedules, priorities, shuffle and recovery in Kotlin. It can be added later on the same protocol.
- **WebView around a page.** Quick to build, but it depends on the WebView of each TV, uses more memory and risks a rejection for minimum functionality.

```
Ingress panel ──┐
HA integration ─┴─ Engine ─ Router ─┬─ HomeAssistant ─ Cast (as today)
                                    └─ TvHub ─ WebSocket :8786 ─ Google TV app
```

## Server (app 0.6.0)

### Components

- `app/tv.py`, new. Contains `TvHub`, with pairing, connections and the state of each screen, and the `/tv/*` routes.
- `Router`, in `app/tv.py`. Implements the existing `Player` interface and chooses an adapter by identifier. TV screens use `tv:<uid>`. The rest goes to `HomeAssistant`. A failure to query Cast does not hide the TV screens.
- `Timeline.upcoming(now)`, new. Returns the next picture, which travels inside each `show` order so that the TV loads it ahead. The `Player` interface and the Cast adapter do not change.
- `Engine.wake(entity)`, new. Cancels the retry delay when a TV reconnects, to resume at once instead of waiting up to 60 s.
- `Library`: new table `televisions(id, secret, model, created)`. The permissions of the remote are saved in the screen as `control` (pause, skip, stop) and `choose` (choose a playlist). Existing data does not change.

### Network

Port 8786, already published, is reused. There are no new ports to configure. The documentation said that this port exposes no control. It now exposes an authenticated control, limited to the screen itself. The management panel stays only in Ingress.

| Route | Use |
| --- | --- |
| `GET /tv/hello` | Identifies HassCast and the supported API range |
| `POST /tv/pair` | Requests pairing. Returns a random identifier and a 6-digit code |
| `GET /tv/pair/{id}` | The TV asks whether it was approved. Delivers the secret until the first connection or expiry |
| `GET /tv/ws` | Authenticated channel for orders and state |
| `GET /tv/image/{id}/{quality}` | Pictures of the current session, with a session token in a header |

The `/cast/*` routes stay the same. The countdown uses the present HLS with a ticket for each screen.

### Pairing

1. The TV looks for `_home-assistant._tcp` with NSD, which Home Assistant already announces, and tries `GET /tv/hello` at that IP on port 8786. If nothing appears, the user enters the IP and port.
2. The TV requests pairing and shows a 6-digit code valid for 5 minutes.
3. The administrator opens **Screens → Add Google TV**, enters the code and a name, and saves. The panel never approves requests without a code.
4. The TV receives its 256-bit secret and connects.

Limits: 5 pending requests in total, expiry after 5 minutes, 10 wrong codes per minute in the panel.

### Security

- Each connection uses a challenge: the server sends a random value and the TV answers with HMAC-SHA256. The secret only travels when pairing.
- Each TV can only control itself. The server ignores any target received and uses the identity of the connection.
- Allowed actions: `play`, `pause`, `resume`, `next`, `previous`, `stop`, `auto`. Two separate permissions for each screen in the panel: control playback and choose playlists.
- Removing the screen in the panel revokes the secret and closes the connection.
- Traffic is HTTP on the LAN, like the present pictures. Someone able to intercept the network during pairing could copy the secret. The documentation asks for a trusted network.

### WebSocket protocol, API 1

- Server to TV: `challenge`, `welcome`, `show` (with the next picture), `countdown`, `stop`, `status` (mode, available playlists, permissions), `revoked`, `error`.
- TV to server: `auth`, `state` (idle, playing, paused, error, plus the current content), `command`.
- Heartbeat every 10 s. Without an answer for 20 s, the screen becomes `unavailable` and the existing recovery acts.
- A TV with an incompatible API shows which side to update.

### Panel and integration

- The panel tells **Google TV** from **Google Cast**. "Confirmed by Cast" becomes "Confirmed by the TV" where it applies.
- The integration receives a new `kinds` field and shows the correct device model. The `cast_entity` attribute only appears on Cast screens. Existing entities and identifiers do not change. An older integration still works.
- Notice in the documentation: one TV may appear both as Cast and as Google TV. Only one should be used, because starting Cast covers the app.

## Google TV app (`android/`)

Kotlin, Compose for TV, OkHttp, kotlinx.serialization, Coil and Media3 with HLS. A single module. `minSdk 26`, `targetSdk 36`. Play requires 34 or more for new TV apps. With 36, the app avoids the local network permission that Android 17 imposes when targeting 37.

Identifier: `com.symphonycr.hasscast`. **It is permanent after the first upload.**

### Units

| Unit | Responsibility |
| --- | --- |
| `discovery` | Find Home Assistant and check `/tv/hello` |
| `pairing` | Request, code and credential |
| `connection` | WebSocket, authentication and reconnection after 1 to 30 s |
| `presentation` | Playback state, without Android dependencies, tested on the JVM |
| `stage` | Draw pictures with a fade, and the countdown with Media3 |
| `ui` | Welcome, code, waiting, controls, settings |
| `boot` | Optional start with the TV |
| `demo` | Included presentation, without a server |

### Behavior

- **Pictures.** Each `show` order includes the next picture, which is downloaded ahead. A `show` produces a 400 ms fade. Vertical pictures have a black background. The app draws on the interface layer, which is 1080p on many 4K TVs. Choosing 4K does not guarantee real 4K in version 1.
- **Lost network.** The last picture stays and the app retries. After 60 s a discreet notice appears. On return, the presentation joins at the current point.
- **Remote.** Center and Play/Pause toggle the pause. Left and right change the picture. Up or down open the local panel: playlist, return to the schedule, stop and settings. Back closes the panel and then leaves to the TV home.
- **Countdown.** Pausing only affects that TV, and resuming jumps to live, because the engine cannot pause the shared stream.
- **Screen on.** Ambient mode is prevented only while a presentation plays. It is allowed when paused, waiting or idle.
- **Leaving.** The video stops and the connection closes. There is no background service.
- **Start with the TV.** Off by default. It needs the overlay permission granted by the user. If the TV does not offer that permission screen, the setting explains that it is not available.
- **Opening from Home Assistant.** The link `hasscast://open`, to use with the Android TV Remote integration in automations. Documented with an example.

## Publication on Google Play

| Requirement | Solution |
| --- | --- |
| Reviewers without Home Assistant | A visible **demo mode** on the welcome screen, with all controls, and instructions in English in the console |
| Leanback activity, 320×180 banner with the name, icon | Own resources based on the present brand |
| Touchscreen not required | Declared in the manifest |
| AAB, 32 and 64 bits, 16 KB pages | Automatic check of the AAB in each build |
| Full navigation with the remote, and Back to the home | Interface tests |
| Public privacy policy, in the listing and the app | Web page |
| Data safety | Declared according to real behavior: no data sent to the developer |
| Listing | Texts, real TV screenshots, banner and graphic in both languages |

Order: internal test, test on real TVs, production. The closed test of 12 people for 14 days is for new personal accounts. The console will confirm that this account does not need it.

Signed with Play App Signing. The upload key and its password stay out of the repository. The owner chooses the password.

Brand risk: the name contains "Cast" and the listing mentions Home Assistant. The listing will say "for Home Assistant", without third-party logos and with a notice of no affiliation. Google could ask for another name.

## Tests

- **Server, pytest:** pairing, expiry, limits, wrong challenge, revocation, isolation between TVs, reconnection, TV and Cast in one playlist, schedules, temporary picture and countdown. The whole present suite must still pass.
- **App, JVM:** states, protocol, loading ahead and reconnection against a simulated server.
- **App, Google TV emulator:** welcome, demo, pairing with the real HassCast server, and remote.
- **Contract:** the same sample JSON messages are validated in Python and Kotlin.
- **Real TV:** 8 hours of playback, network cut, server restart, TV restart, start with the TV and countdown. Without this there is no production release.

## Phases

Each phase ends in something that can be checked.

1. **Protocol and server.** `tv.py`, router, pairing and tests. Result: a simulated client receives a playlist.
2. **Panel and integration.** Add Google TV, kinds of screen and texts. Result: complete pairing from the panel.
3. **Android base.** Project, discovery, pairing and connection. Result: a paired emulator.
4. **Playback.** Pictures, loading ahead, countdown and recovery. Result: a TV and a simulated Cast share a playlist.
5. **Local control, demo, start with the TV and languages.** Result: the complete app in the emulator.
6. **Play preparation.** Resources, privacy, listing, signed AAB and compliance audit.
7. **Internal test and real TVs.** Publish app 0.6.0 before the TV app, which needs it.
8. **Production.** Sent to review with the express confirmation of the owner.

## Open risks

- Google does not document the start with the TV for televisions. It is validated in phase 7 and may be limited to some models.
- The ambient mode rules mention video or animation started by the user and do not clarify presentations of still pictures.
- NSD fails between VLANs. Entering the IP by hand covers it.
