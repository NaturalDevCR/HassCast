# HassCast para Home Assistant

La app administra las imágenes, las playlists, la agenda y las sesiones Cast. La integración personalizada permite controlarla desde el editor de automatizaciones, los paneles y las acciones de Home Assistant. Usa Home Assistant OS con Core 2026.12.0 o posterior y la app HassCast 0.4.0 o posterior.

## Instalación mediante HACS o Marketplace

1. [Instala la app HassCast](../README.md#instalar) con Supervisor y comprueba que está iniciada.
2. Abre Marketplace o HACS y entra en **Repositorios personalizados**. Agrega `https://github.com/NaturalDevCR/HassCast` como **Integración**. Descarga HassCast y sigue cualquier aviso de reinicio de Core. La integración se distribuye por enlace personalizado.
3. En **Ajustes → Dispositivos y servicios**, confirma la tarjeta de HassCast o pulsa **Añadir integración → HassCast** y confirma. La entrada de configuración identifica la app por su slug. No hace falta introducir una dirección o copiar un token.
4. Comprueba que el sensor de conexión está activo. Añade pantallas desde la app cuando estés listo. Las entidades nuevas aparecen al actualizar el estado, normalmente en cinco segundos. El descubrimiento y la consulta de estado no envían órdenes Cast.

Si actualizas desde 0.2.0, actualiza la app en Supervisor y descarga la integración por separado. Para versiones siguientes mantén ambos componentes al día. Si no conecta, comprueba la versión de la app y que está iniciada y vuelve a abrir la configuración de la integración. El puerto 8100 es interno de Supervisor y requiere una clave de la app que cambia al arrancar. No lo publiques en la red. La conexión de la integración se renueva automáticamente al cambiar la clave.

## Entidades

Los nombres de ejemplo corresponden a una instalación nueva sin conflictos de identificadores. Usa los identificadores reales que muestre Home Assistant.

| Entidad general | Función |
|---|---|
| `binary_sensor.hasscast_conexion` | Conexión entre Core y la app |
| `sensor.hasscast_pantallas` | Número de pantallas configuradas |
| `sensor.hasscast_playlists` | Número de playlists |
| `sensor.hasscast_imagenes` | Número de imágenes |
| `switch.hasscast_programacion` | Control general de la agenda. Activarlo puede iniciar una presentación |

Por ejemplo, al guardar una pantalla llamada Recepción se crean estas entidades.

| Entidad por pantalla | Función |
|---|---|
| `media_player.hasscast_recepcion` | Reproducir, pausar, reanudar, detener y cambiar de imagen. Indica el estado del motor de HassCast |
| `select.hasscast_recepcion_playlist` | Guardar la asignación para el siguiente inicio manual sin iniciar reproducción ni interrumpir la lista en curso |
| `sensor.hasscast_recepcion_imagen_actual` | Imagen prevista. Los atributos `confirmed`, `fetched`, `temporary`, `retries` y `error` aportan diagnóstico |
| `sensor.hasscast_recepcion_sincronizacion` | Estado de sincronización. Incluye `offset_ms`, `reference`, `peers`, `countdown` y `confirmed` |
| `sensor.hasscast_recepcion_ultimo_error` | Último mensaje registrado, con hora UTC en `at`, error vigente en `current_error` y reintentos en `retries` |
| `binary_sensor.hasscast_recepcion_conectado` | Disponibilidad de la entidad Cast o conexión de la app de Google TV. No indica si está encendido el panel físico |
| `switch.hasscast_recepcion_programacion` | Suspender o retomar el horario de esa pantalla. Para activarlo debe estar activa la agenda general |

El sensor de sincronización distingue `stopped`, `solo`, `temporary`, `live`, `waiting`, `order`, `paused`, `offset`, `aligned` y `confirmed`. Para detectar desfases de más de 250 ms usa `offset`. El último error es histórico. Usa su atributo `current_error` para detectar un fallo vigente.

Al retirar una pantalla de HassCast sus entidades pasan a no disponibles. Si la vuelves a registrar con la misma entidad Cast recupera los identificadores. Home Assistant conserva los nombres de dispositivo personalizados.

## Acciones

Usa como destinos los reproductores **de HassCast**. Puedes elegir varios en una sola acción para enviar un único comando de grupo. Los ejemplos son fragmentos para el editor de acciones. Los que reproducen contenido pueden cambiar la entrada o encender el televisor.

| Acción | Uso |
|---|---|
| `hasscast.catalog` | Consultar nombres e IDs de playlists e imágenes. Devuelve datos, requiere administración y no usa destinos |
| `hasscast.play_playlist` | Asignar e iniciar la lista indicada en `playlist` |
| `hasscast.pause`, `hasscast.resume`, `hasscast.stop` | Pausar, continuar o detener |
| `hasscast.next`, `hasscast.previous`, `hasscast.restart` | Avanzar, retroceder o volver al inicio |
| `hasscast.sync_group` | Sincronizar dos o más pantallas que ya reproducen la misma lista. La referencia es la primera entidad en orden alfabético |
| `hasscast.show_image` | Mostrar `image` durante `duration` segundos, entre 5 y 86400, con 60 por defecto |
| `hasscast.countdown` | Iniciar la animación de fin de año con el fondo, zona horaria y saludo guardados en la app. El inicio es inmediato |
| `hasscast.end_countdown` | Finalizar antes del retorno automático a los dos minutos de medianoche. Selecciona solo pantallas con la cuenta atrás activa |
| `hasscast.resume_schedule` | Volver a la agenda general activa. Si no hay franja aplicable se detiene la presentación |

Consulta de solo lectura para obtener los identificadores en las claves de `catalogo.playlists` y `catalogo.images`.

```yaml
action: hasscast.catalog
response_variable: catalogo
```

Para iniciar una lista en dos destinos, indica su ID o un nombre único exacto. Los nombres duplicados requieren el ID.

```yaml
action: hasscast.play_playlist
target:
  entity_id:
    - media_player.hasscast_recepcion
    - media_player.hasscast_lobby
data:
  playlist: Bienvenida
```

Para mostrar un aviso temporal en una pantalla se usa una imagen existente en la biblioteca.

```yaml
action: hasscast.show_image
target:
  entity_id: media_player.hasscast_recepcion
data:
  image: Aviso.jpg
  duration: 90
```

Al terminar se recupera el punto actual de la presentación manual previa, incluida su pausa, o el horario vigente. Si no hay presentación ni horario, la emisión se detiene. Otra imagen temporal sustituye el aviso en curso. Detener o iniciar manualmente cancela la vuelta y suspende la programación para los destinos si estaba activa. El temporizador no sobrevive a un reinicio de la app. HassCast cede la pantalla si detecta otra reproducción.

Para retomar una franja tras una intervención manual, con la programación general habilitada, usa lo siguiente.

```yaml
action: hasscast.resume_schedule
target:
  entity_id: media_player.hasscast_recepcion
```
