# HassCast

Cartelería digital local para Home Assistant OS y Google TV. Administra imágenes y playlists desde un panel Ingress en español y elige uno o varios televisores. Cada pantalla admite una lista independiente o una presentación compartida.

[Agregar repositorio a Home Assistant](https://my.home-assistant.io/redirect/supervisor_addon/?repository_url=https%3A%2F%2Fgithub.com%2FNaturalDevCR%2FHassCast)

![Panel inicial de HassCast](docs/panel.png)

## Instalar

1. Abre **Ajustes → Aplicaciones → Tienda de aplicaciones → ⋮ → Repositorios**. Agrega `https://github.com/NaturalDevCR/HassCast`.
2. Busca HassCast, instala, inicia la app y activa **Mostrar en la barra lateral**. La instalación compila el contenedor localmente y requiere Internet. Se admiten amd64 y aarch64.
3. Instala la app HassCast en cada televisor Google TV y añádelo desde **Pantallas → Añadir Google TV**.
4. Sigue la [guía de uso, red y actualización](app/DOCS.md). En la primera ejecución no hay pantallas asociadas.

## Integración para automatizaciones

En HACS o Marketplace agrega este mismo repositorio como **Integración** y descarga HassCast. En **Ajustes → Dispositivos y servicios** confirma la integración descubierta o añade HassCast. Se requieren Home Assistant Core 2026.12 o posterior y la app HassCast 0.4.0 o posterior en Home Assistant OS.

[Instalación, entidades, acciones y ejemplos de automatización](docs/integracion.md)

## Fin de año y monitoreo

En **Fin de año** elige la zona horaria, la imagen de fondo y el mensaje. **Simular medianoche** reproduce la animación solo en el panel. En **Programar inicio** elige una fecha, una hora y uno o varios televisores. El inicio es único y se puede editar o cancelar. Consulta la [guía de programación de fin de año](app/DOCS.md#programar-el-inicio-de-fin-de-año). La app genera localmente un vídeo HLS silencioso con FFmpeg y H.264. Usa las fuentes [Cinzel](app/fonts/Cinzel-OFL.txt) y [Montserrat](app/fonts/Montserrat-OFL.txt) bajo la licencia SIL Open Font License.

![Vista previa de fin de año](docs/contador.png)

En **Monitoreo** consulta el historial local de cada pantalla y los desfases entre las listas en curso. Consulta la [guía de diagnóstico](app/DOCS.md#monitoreo) para interpretar las señales de Cast.

## App de Google TV

El código está en [`android/`](android/). Muestra las presentaciones con transiciones configurables por playlist, sigue el reloj del servidor en la cuenta atrás y permite controlar ese televisor con su mando según los permisos del panel. Consulta la [guía](app/DOCS.md#google-tv) y la [política de privacidad](docs/privacidad.md).

Google Cast se retira en dos pasos. La versión 0.6 mantiene las pantallas Cast ya configuradas y la siguiente dejará de admitirlas.

## Funcionamiento

El backend Python usa aiohttp, SQLite y Pillow. El panel HTML, CSS y JavaScript se comunica por HTTP y WebSocket a través de [Ingress](https://contributors.home-assistant.io/apps/guides/ingress/). La app usa la [API de Home Assistant mediante Supervisor](https://contributors.home-assistant.io/apps/guides/communication/) para consultar las entidades Cast y llamar a las acciones del reproductor. El permiso de Supervisor de nivel predeterminado permite consultar la IP local. Los iconos de [Lucide](https://lucide.dev/) están incluidos con su [licencia](app/LUCIDE-LICENSE).

En las pantallas Cast se usa el receptor integrado con JPEG, un [formato compatible](https://developers.google.com/cast/docs/media). Cada cambio solicita la siguiente imagen mediante media_player.play_media, sin enviar una parada intermedia. Así se aprovecha el descubrimiento y la conexión que ya gestiona Home Assistant. Una conexión directa con PyChromecast exigiría gestionar de nuevo el descubrimiento y el ciclo de conexión, y no eliminaría las limitaciones del receptor. El servicio de imágenes utiliza una IP LAN para evitar problemas de DNS de los televisores.

El reloj central calcula la imagen actual sin acumular el tiempo de respuesta de cada TV. Cada envío se procesa por separado. Cast puede mostrar transiciones negras, logos o carga, limitar la resolución, cerrar sesiones o introducir desfases. No se garantiza sincronización de fotogramas ni reproducción continua durante horas sin pruebas físicas. El funcionamiento de HassCast es local y no usa servicios de pago. El receptor de Google puede necesitar acceso a Internet. Los intervalos cortos incrementan los cambios de estado en el historial de Home Assistant.

## Alcance

HassCast incluye biblioteca y categorías, listas en bucle, vista previa, grupos, programación semanal y por fecha, prioridades, listas predeterminadas, sincronización y recuperación automática. La programación general comienza desactivada. Consulta la [guía de horarios y recuperación](app/DOCS.md#programación-semanal) antes de activarla.

![Calendario de ejemplo con receptores simulados](docs/agenda.png)

La integración incluye avisos temporales con retorno a la presentación. El control de la alimentación de los televisores queda para otra versión. El motor está separado del adaptador Cast mediante la interfaz Player.

## Desarrollo

Con Python 3.13 y Docker, desde la raíz del repositorio ejecuta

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

Las pruebas usan receptores simulados. Con Chrome instalado puedes ejecutar `CHROME_CHANNEL=chrome pytest -q` en lugar de instalar Chromium. La app real requiere Supervisor. El servidor Ingress solo admite la dirección interna de Supervisor. El panel y su API de administración no se publican en el puerto multimedia. Ese puerto acepta televisores Google TV emparejados con un código, y cada uno solo puede controlar su propia pantalla.

La app de Google TV requiere Android Studio o el SDK de Android con la plataforma 37. Desde `android/`:

```sh
./gradlew testDebugUnitTest lintDebug assembleDebug
python tools/server.py
```

`tools/server.py` ejecuta el servidor real con imágenes de muestra para probar la app sin Home Assistant. En el emulador escribe la dirección `10.0.2.2`. `tools/sign.sh` crea la clave de subida la primera vez y genera el paquete firmado. La clave y `android/keystore.properties` no forman parte del repositorio.

La prueba de Core arranca Home Assistant 2026.12.3 en un contenedor aislado sin red externa. Simula el descubrimiento de Supervisor y los receptores Cast, y usa la API HTTP de la app y los servicios reales de Core.
