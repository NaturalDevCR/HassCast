# Servidor para Google TV · Plan de implementación

Plan de la fase 1 del [diseño](../specs/2027-01-01-google-tv-design.md). Las fases 2 a 8 tienen su propio plan cuando les toca.

**Objetivo:** un cliente WebSocket emparejado recibe una playlist, la confirma y puede controlar solo su pantalla.

**Arquitectura:** `TvHub` guarda credenciales y conexiones. `Router` implementa `Player` y reparte entre Cast y TV según el prefijo `tv:`. El motor sigue siendo la única autoridad.

## Restricciones

- Python 3.13, aiohttp, SQLite. Sin dependencias nuevas.
- Cast se comporta igual que antes. Las 64 pruebas existentes siguen pasando.
- Sin puertos nuevos. Las rutas `/tv/*` van en 8786.
- El panel de administración sigue solo en Ingress.
- Textos de usuario en español.

## Archivos

| Archivo | Cambio |
| --- | --- |
| `app/tv.py` | Nuevo: `TvHub`, `Router`, `routes` |
| `app/cast.py` | `television(entity)` |
| `app/library.py` | Tabla `televisions`, `pair`, `unpair` |
| `app/playback.py` | `Timeline.upcoming`, `Engine.wake`, textos según el tipo de pantalla, pausa local de la cuenta atrás |
| `app/server.py` | Acciones `pair_tv` y `tv_control`, revocación en `remove`, rutas y arranque |
| `tests/test_tv.py` | Nuevo |
| `tests/tv_protocol.json` | Mensajes de ejemplo compartidos después con Kotlin |

## Tareas

Cada tarea empieza por la prueba que falla y termina con la batería completa y `ruff`.

### 1. Credenciales y emparejamiento

- [x] `Library.pair(entity, secret, model)`, `Library.unpair(entity)` y `Library.televisions: dict[str, dict]`.
- [x] `TvHub.request(model) -> dict(id, code, expires_in)`. `TvHub.approve(code) -> str`. `TvHub.poll(id) -> dict`.
- [x] Pruebas: aprobación, código erróneo, caducidad a 5 minutos, 5 solicitudes, 10 errores por minuto, entrega repetida hasta conectar.

### 2. Canal autenticado

- [x] `GET /tv/ws`: `challenge`, `auth` con HMAC-SHA256 de `nonce:screen`, `welcome` con token de sesión.
- [x] Una conexión por pantalla. La nueva sustituye a la anterior.
- [x] Pruebas: prueba incorrecta, pantalla desconocida, API incompatible, sustitución.

### 3. Reproducción

- [x] `Router.discover/state/show/stop/timezone/local_ip/api`.
- [x] `show` con imagen actual y siguiente. `countdown` con la ruta HLS. `stop`.
- [x] `GET /tv/image/{id}/{quality}` limitado a la sesión actual de esa pantalla.
- [x] Pruebas: TV y Cast con la misma playlist, confirmación, reconexión inmediata, contenido desconocido tras reiniciar, imagen ajena denegada.

### 4. Control local y revocación

- [x] `command` limitado a `play`, `pause`, `resume`, `next`, `previous`, `stop`, `auto`, siempre sobre la propia pantalla.
- [x] `status` cuando cambia algo. Sin playlists si el control está desactivado.
- [x] Quitar la pantalla envía `revoked`, cierra la conexión y borra el secreto.
- [x] Pruebas: destino ajeno ignorado, acción prohibida, control desactivado, revocación.

### 5. Arranque real

- [x] `main()` crea `HomeAssistant`, `TvHub` y `Router`.
- [x] Prueba de extremo a extremo con sockets reales y la prueba de Core en Docker.

## Verificación

```sh
CHROME_CHANNEL=chrome pytest -q
ruff check app custom_components tests
tests/core_smoke.sh
docker build -t hasscast:local app
```
