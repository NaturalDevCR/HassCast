# Vídeos y contenido externo en HassCast · Diseño

Estado: aprobado por el propietario el 1 de enero de 2027.

## Objetivo

Mostrar vídeos, también en 4K, en las mismas playlists que las imágenes, con bucle opcional. Permitir que Home Assistant envíe a HassCast contenido de otras fuentes, como el almacenamiento local, una URL de otra app o una cámara.

### Pedido por el propietario

| Tema | Requisito |
| --- | --- |
| Formatos | Aceptar más formatos, no solo MP4 |
| Resolución | Admitir 4K |
| Bucle | Elegir si un vídeo se repite |
| Origen | Enviar contenido desde Home Assistant de forma programática |

### Propuesto, sujeto a aprobación

| Tema | Propuesta |
| --- | --- |
| Formatos que el televisor no reproduce | Convertirlos en segundo plano |
| Tamaño | Hasta 4 GB por archivo, sin límite de duración. Se reservan 2 GB libres en el disco |
| Sincronización | Inicio casi simultáneo, sin igualar fotogramas entre televisores |
| Copias de seguridad | Excluir los archivos de vídeo |
| Sonido | Silencio por defecto en playlists. Con sonido al enviar desde Home Assistant |
| Pantallas Cast | Se retiran antes, como ya está decidido. Los vídeos son solo para Google TV |

### Fuera de este diseño

YouTube, Netflix y contenido con DRM, RTSP directo, edición o recorte de vídeos, subtítulos, control de volumen por pantalla, varios contenidos a la vez en una pantalla y sincronización exacta.

## Enfoque elegido

El servidor prepara cada vídeo una vez y sigue siendo la autoridad del tiempo. El televisor descarga el archivo, lo guarda y lo repite por sí mismo.

Alternativas descartadas:

- **Emitir un HLS continuo, como la cuenta atrás.** Iguala los televisores, pero codifica sin parar, no permite 4K en equipos modestos y depende siempre de la red.
- **Que el televisor abra siempre el origen.** No necesita conversión, pero falla con formatos no admitidos, direcciones internas y certificados locales. Se usa solo para las emisiones en directo.

## Biblioteca

Un vídeo es un elemento más de la biblioteca. Conserva su fila en `images`, con el primer fotograma como imagen en los tres tamaños. Así sirven sin cambios las miniaturas, las playlists y las transiciones. La tabla nueva `videos(id, duration, width, height, fps, hdr, audio, state, error, variants)` guarda el resto. Los archivos van a `/data/media`, fuera de la base de datos. Los datos existentes no cambian.

### Entradas admitidas

- Vídeo: MP4, M4V, MOV, MKV, WebM, AVI, MPEG, TS, 3GP, WMV y GIF animado. Códecs H.264, HEVC, VP8, VP9, AV1, MPEG-2, MPEG-4 y ProRes. El FFmpeg incluido ya los decodifica.
- Imagen: se añaden AVIF y HEIC a JPG, PNG y WebP. HEIC necesita el paquete `pillow-heif`.

El contenido del archivo decide el tipo, no su extensión.

### Preparación

Una cola con un trabajo a la vez, baja prioridad y pausa durante la cuenta atrás. El panel muestra progreso, error y la opción de cancelar. Un vídeo sin terminar no se puede añadir a una playlist.

| Versión | Contenido | Cuándo |
| --- | --- | --- |
| `original` | Mismo vídeo sin recodificar, en MP4 con arranque rápido, hasta 4K | El códec es H.264, HEVC, VP9 o AV1 |
| `compatible` | H.264 de 8 bits hasta 1080p, 60 fps, audio AAC. El HDR se convierte a color normal | El original no es ya equivalente |

Copiar sin recodificar tarda segundos. Recodificar puede tardar varias veces lo que dura el vídeo en un equipo modesto. El servidor nunca codifica en 4K. Un vídeo 4K en ProRes u otro códec sin versión `original` se muestra en 1080p, y el panel lo indica.

### Subida

El panel envía el archivo en partes de 8 MB, con progreso y reintento por parte. No depende del límite de Ingress ni guarda el archivo en memoria. Las subidas incompletas se borran a las 24 horas.

**Añadir desde Home Assistant** muestra las carpetas de `/media`, montadas en solo lectura, e importa una copia. Borrar el archivo de origen no afecta a las playlists. El almacenamiento de red que Home Assistant monta en `/media` también aparece.

### Copias de seguridad

`backup_exclude` omite los archivos de `/data/media`. La base de datos sí se copia. Tras restaurar en otro equipo, el vídeo aparece como **Falta el archivo**, su playlist muestra el primer fotograma y **Reemplazar** lo recupera sin rehacer nada. La documentación lo avisa.

## Bucle y duración

| Dónde | Opción | Resultado |
| --- | --- | --- |
| Vídeo en una playlist | **Una vez** (por defecto) | Dura lo que dura el vídeo |
| Vídeo en una playlist | **En bucle durante** | Se repite hasta cumplir el tiempo elegido y se corta ahí |
| Playlist | **Repetir** (por defecto) | Vuelve a empezar, como ahora |
| Playlist | **Una sola pasada** | Al acabar vuelve al horario vigente o detiene la presentación |

Un vídeo solo en una playlist que se repite queda en bucle continuo. Si una playlist de una sola pasada la inicia un horario, conserva su último elemento hasta que acaba la franja: la imagen, el último fotograma o el vídeo en bucle.

`Timeline` acepta duraciones decimales. Cada vídeo ocupa su duración más 0,5 s de margen, en los que el televisor mantiene el último fotograma. Así no se corta el final si tarda en arrancar. En bucle continuo no hay margen: el televisor repite sin recibir órdenes nuevas. Las imágenes mantienen el mínimo de 5 segundos. Los vídeos pueden durar menos.

El motor identifica cada envío también por su posición en la lista, para que dos apariciones seguidas del mismo vídeo se reproduzcan dos veces.

## App de Google TV (1.1.0)

- **Reproductor.** Media3, ya incluido, con `REPEAT_MODE_ONE` en los bucles. El vídeo usa su propia superficie y puede salir en 4K real, a diferencia de las imágenes.
- **Transiciones.** Los efectos no se aplican a la superficie de vídeo. La app anima el primer fotograma como una imagen y arranca el vídeo debajo. Las cinco transiciones siguen disponibles.
- **Elección de versión.** Al conectar, la app informa de los códecs y la resolución que admite. El servidor envía `original` si la pantalla está en 4K y el televisor lo admite. En otro caso envía `compatible`. Si `original` falla, la app pide `compatible` sin detener la playlist.
- **Caché.** Guarda los vídeos completos y borra los menos usados. El límite es el menor entre 4 GB y una cuarta parte del espacio libre. Lo que no cabe se lee por red.
- **Sin conexión.** Un bucle guardado continúa. Una playlist con varios elementos se queda en el actual, igual que ahora.
- **Mando.** Pausa detiene el vídeo en su punto. Izquierda y derecha cambian de elemento.
- **Emisiones.** Incluye HLS, ya presente, y el módulo DASH de Media3. Se usan desde la segunda entrega.
- **Inicio tardío.** La orden incluye la posición. Un televisor que se reconecta entra en el punto actual.

### Protocolo

La API sigue en 1. `auth` añade `video` con los códecs y la resolución de cada uno. El mensaje `show` no cambia de forma: su imagen puede llevar un campo `video` con las rutas por orden de preferencia, la posición, la duración, el bucle y el sonido. El siguiente elemento lo lleva también para descargarlo antes. El televisor responde con el `state` actual, que añade `problem` si el vídeo falla.

La app 1.0.0 ignora ese campo y muestra el primer fotograma como imagen fija durante el tiempo del vídeo. El panel marca esa pantalla con **Actualiza la app para ver vídeos**.

`GET /tv/video/{id}/{variant}` sirve rangos de bytes con el mismo token de sesión que las imágenes y solo para contenido de la sesión actual.

## Enviar contenido desde Home Assistant

La integración usa el mecanismo estándar. Cada `media_player.hasscast_*` admite `media_player.play_media` y el navegador de medios. Cualquier automatización, script, panel o app que use la API de Home Assistant puede enviar contenido. HassCast no abre otro puerto ni crea otra contraseña.

```yaml
action: media_player.play_media
target:
  entity_id: media_player.hasscast_recepcion
data:
  media:
    media_content_id: media-source://media_source/local/promos/verano.mkv
    media_content_type: video/x-matroska
  extra:
    loop: true
    duration: 600
    sound: false
```

### Orígenes

| Origen | Cómo llega al televisor |
| --- | --- |
| Biblioteca de HassCast: playlist, imagen o vídeo | Igual que al iniciarlo en el panel |
| Archivo de `/media` | La integración pasa la ruta y el servidor lo lee directamente |
| Otra fuente de medios de Home Assistant | La integración obtiene su URL y el servidor la retransmite |
| URL `http` o `https` de un archivo, por ejemplo de otra app | El servidor la retransmite |
| Emisión HLS o DASH, incluidas las cámaras con HLS de Home Assistant | El televisor la abre directamente, porque no hay archivo que preparar |

Los envíos no se guardan en la biblioteca. Si el televisor admite el formato, empieza al momento. Si no, el servidor lo convierte, la entidad muestra `buffering` y empieza al terminar. Las conversiones temporales se reutilizan y ocupan como máximo 5 GB.

### Opciones

| Opción en `extra` | Valor por defecto |
| --- | --- |
| `loop` | `false` |
| `duration`, en segundos | 60 en imágenes. En vídeos, hasta que acaben. Con `loop` o en directo, hasta detenerlo |
| `sound` | `true` |
| `transition` | `fade` |
| `title` | Nombre del archivo |

Al terminar, la pantalla vuelve a la playlist u horario anterior, con el mecanismo temporal que ya usa `hasscast.show_image`. Varias pantallas en la misma acción empiezan juntas.

La acción nueva `hasscast.import_media` guarda el contenido en la biblioteca con `name` y `category`, y puede añadirlo a una playlist con `playlist`. Devuelve el identificador.

La entidad añade posición, duración, título y el estado `buffering`. Las entidades y acciones actuales no cambian.

### Cinema Studio

Cinema Studio prepara clips, los elige por temporada y colección, y devuelve en `cinema_studio.select_next_clip` una URI `media-source://` de un MP4 guardado en `/media`. HassCast la reproduce sin cambios en Cinema Studio y sin duplicar su biblioteca.

```yaml
- action: cinema_studio.select_next_clip
  response_variable: clip
- action: media_player.play_media
  target:
    entity_id: media_player.hasscast_recepcion
  data:
    media:
      media_content_id: "{{ clip.media_content_id }}"
      media_content_type: "{{ clip.media_content_type }}"
```

La entidad publica en `media_content_id` la misma URI que recibió. Los scripts que confirman la reproducción buscando `clip_id` en ese atributo siguen funcionando. Un clip en bucle puede durar más que la retención de archivos de Cinema Studio: el televisor continúa con su copia en caché.

### Seguridad

- Solo la integración, con su clave interna, puede enviar orígenes. El televisor nunca propone una URL.
- Se aceptan `http` y `https`. Se bloquean las direcciones del propio contenedor y de la red interna de Supervisor, salvo Home Assistant. La comprobación se repite en cada redirección.
- Las rutas se limitan a `/media`, también después de resolver enlaces simbólicos.
- Las URL pueden llevar claves. No se escriben en el historial, el registro ni el panel. En las emisiones directas el televisor sí recibe la URL completa.
- FFmpeg trata archivos no fiables: se ejecuta con los protocolos limitados a archivos locales, sin abrir direcciones de red, tiempo máximo y límite de resolución.

## Panel

- **Biblioteca** acepta vídeos, muestra duración, resolución y progreso, y permite reproducir una vista previa de la versión compatible.
- **Playlists** ofrece por vídeo **Una vez** o **En bucle durante**, y **Sonido**. La playlist ofrece **Repetir** o **Una sola pasada**.
- **Ajustes** muestra el espacio usado por los vídeos y el disponible.

## Errores

| Caso | Resultado |
| --- | --- |
| Archivo dañado o no admitido | El panel o la acción devuelve la causa. No queda nada a medias |
| Disco sin espacio | Se rechaza antes de empezar |
| El servidor se reinicia al convertir | El trabajo vuelve a empezar |
| El vídeo no se reproduce en el televisor | Prueba la versión compatible. Si también falla, muestra el primer fotograma y registra el error |
| La URL deja de responder | Reintenta 30 s y vuelve al contenido anterior |
| La cámara solo ofrece WebRTC | La acción devuelve un error claro |

## Entrega

1. **HassCast 0.7.0 y app 1.1.0.** Retirada de Cast, con un paso para pasar cada pantalla Cast a la app sin perder sus horarios, vídeos en la biblioteca, formatos, 4K, bucle y sonido.
2. **HassCast 0.8.0, integración 0.6.0.** `play_media`, navegador de medios, URL, emisiones e `import_media`. La app 1.1.0 ya incluye el reproductor de emisiones, así que esta fase no necesita otra versión en Google Play.

La fase 1 se publica cuando Google apruebe la 1.0.0 y se pruebe en un televisor real. La declaración de datos de Google Play no cambia: el tráfico sigue entre el televisor y la red del usuario, salvo las URL externas que el propio usuario envíe. La política de privacidad debe mencionarlo.

## Pruebas

- **Servidor:** muestras pequeñas de cada formato generadas con FFmpeg, rotación, HDR, archivos dañados, subida por partes, disco lleno, reinicio, rangos de bytes y permisos.
- **Tiempo:** duraciones decimales, bucle, una sola pasada, pausa, horarios y dos vídeos iguales seguidos.
- **Compatibilidad:** la app 1.0.0 recibe imágenes fijas y los datos de 0.6.0 se conservan.
- **Integración:** cada origen, varias pantallas, regreso al contenido anterior, rutas fuera de `/media` y direcciones bloqueadas, contra Home Assistant Core real.
- **App:** protocolo, elección de versión y caché en JVM. Transiciones y bucle en el emulador.
- **Televisor real:** 4K, sonido, continuidad del bucle y 24 horas seguidas. El emulador no demuestra el 4K ni los códecs del televisor.

## Riesgos

- El 4K depende del televisor. Uno que no admita el códec verá 1080p.
- El tiempo de conversión en equipos modestos no está medido. Se medirá antes de publicar cifras.
- El bucle puede mostrar una pausa muy breve al reiniciar en algunos modelos.
