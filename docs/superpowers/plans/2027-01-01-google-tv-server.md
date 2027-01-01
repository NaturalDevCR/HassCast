# Server for Google TV · Implementation plan

Plan for phase 1 of the [design](../specs/2027-01-01-google-tv-design.md).

**Goal:** a paired WebSocket client receives a playlist, confirms it and can control only its own screen.

**Architecture:** `TvHub` keeps credentials and connections. `Router` implements `Player` and chooses between Cast and TV by the `tv:` prefix. The engine remains the only authority.

## Constraints

- Python 3.13, aiohttp, SQLite. No new dependencies.
- Cast behaves as before. The 64 existing tests still pass.
- No new ports. The `/tv/*` routes are on 8786.
- The management panel stays only in Ingress.

## Files

| File | Change |
| --- | --- |
| `app/tv.py` | New: `TvHub`, `Router`, `routes` |
| `app/cast.py` | `television(entity)` |
| `app/library.py` | Table `televisions`, `pair`, `unpair` |
| `app/playback.py` | `Timeline.upcoming`, `Engine.wake`, texts by kind of screen, local pause of the countdown |
| `app/server.py` | Actions `pair_tv` and `tv_control`, revocation in `remove`, routes and startup |
| `tests/test_tv.py` | New |
| `tests/tv_protocol.json` | Sample messages shared later with Kotlin |

## Tasks

Each task starts with a failing test and ends with the full suite and `ruff`.

### 1. Credentials and pairing

- [x] `Library.pair(entity, secret, model)`, `Library.unpair(entity)` and `Library.televisions: dict[str, dict]`.
- [x] `TvHub.request(model) -> dict(id, code, expires_in)`. `TvHub.approve(code) -> str`. `TvHub.poll(id) -> dict`.
- [x] Tests: approval, wrong code, expiry after 5 minutes, 5 requests, 10 errors per minute, repeated delivery until the connection.

### 2. Authenticated channel

- [x] `GET /tv/ws`: `challenge`, `auth` with HMAC-SHA256 of `nonce:screen`, `welcome` with a session token.
- [x] One connection for each screen. A new one replaces the previous one.
- [x] Tests: wrong proof, unknown screen, incompatible API, replacement.

### 3. Playback

- [x] `Router.discover/state/show/stop/timezone/local_ip/api`.
- [x] `show` with the current and next picture. `countdown` with the HLS route. `stop`.
- [x] `GET /tv/image/{id}/{quality}` limited to the current session of that screen.
- [x] Tests: TV and Cast with the same playlist, confirmation, immediate reconnection, unknown content after a restart, denied picture of another session.

### 4. Local control and revocation

- [x] `command` limited to `play`, `pause`, `resume`, `next`, `previous`, `stop`, `auto`, always on its own screen.
- [x] `status` when something changes. No playlists when control is off.
- [x] Removing the screen sends `revoked`, closes the connection and deletes the secret.
- [x] Tests: ignored foreign target, forbidden action, control off, revocation.

### 5. Real startup

- [x] `main()` creates `HomeAssistant`, `TvHub` and `Router`.
- [x] End-to-end test with real sockets, and the Core test in Docker.

## Verification

```sh
CHROME_CHANNEL=chrome pytest -q
ruff check app custom_components tests
tests/core_smoke.sh
docker build -t hasscast:local app
```
