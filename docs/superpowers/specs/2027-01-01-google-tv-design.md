# HassCast para Google TV · Diseño

Estado: aprobado el 2027-01-01.

## Objetivo

Publicar en Google Play una app nativa para Google TV y Android TV que se empareja con una instalación de HassCast en Home Assistant OS y funciona como una pantalla más. El modo Google Cast actual sigue igual. Ambos tipos de pantalla conviven en las mismas playlists, horarios, grupos y cuenta atrás.

Beneficio frente a Cast: la app controla la imagen, así que precarga la siguiente, hace una transición sin negro ni logos y confirma lo que realmente muestra.

### Decisiones tomadas

| Tema | Decisión |
| --- | --- |
| Rol en el TV | Reproductor y control local de ese mismo televisor |
| Arranque | Con la app abierta. Autoarranque opcional, sujeto al modelo |
| Publicación | Google Play, cuenta de organización existente |
| Red | Solo red local. Sin nube, cuentas, anuncios ni analítica |
| Idiomas | Español e inglés |

### Fuera de la versión 1

Panel completo en el TV, acceso remoto fuera de la LAN, modo kiosco estricto, vídeos en la biblioteca, bucle sin conexión, conversión automática de una pantalla Cast en pantalla TV, varias instalaciones de HassCast por televisor.

## Enfoque elegido

El servidor sigue siendo la única autoridad del tiempo y el contenido. El TV mantiene un WebSocket y obedece órdenes.

Alternativas descartadas:

- **Motor autónomo en el TV.** Permite seguir sin servidor, pero duplica horarios, prioridades, mezcla y recuperación en Kotlin. Se puede añadir después sobre el mismo protocolo.
- **WebView que envuelve una página.** Es rápido de hacer, pero depende del WebView de cada televisor, consume más memoria y se expone a rechazo por funcionalidad mínima.

```
Panel Ingress ─┐
Integración HA ┴─ Engine ─ Router ─┬─ HomeAssistant ─ Cast (igual que hoy)
                                   └─ TvHub ─ WebSocket :8786 ─ App Google TV
```

## Servidor (add-on 0.6.0)

### Componentes

- `app/tv.py`, nuevo. Contiene `TvHub`, con el emparejamiento, las conexiones y el estado por pantalla, y las rutas `/tv/*`.
- `Router`, en `app/tv.py`. Implementa la interfaz `Player` existente y elige adaptador por identificador. Las pantallas TV usan `tv:<uid>`. El resto va a `HomeAssistant`. Un fallo al consultar Cast no oculta las pantallas TV.
- `Timeline.upcoming(now)`, nuevo. Indica la siguiente imagen, que viaja dentro de cada orden `show` para precargarla. La interfaz `Player` y el adaptador Cast no cambian.
- `Engine.wake(entity)`, nuevo. Cancela la espera de reintento cuando un TV se reconecta, para reanudar de inmediato en vez de esperar hasta 60 s.
- `Library`: tabla nueva `televisions(id, secret, model, created)`. Los permisos del mando se guardan en la pantalla como `control` (pausar, avanzar, detener) y `choose` (elegir playlist). Los datos existentes no cambian.

### Red

Se reutiliza el puerto 8786, ya publicado. No hay puertos nuevos que configurar. Hoy la documentación dice que ese puerto no expone control; pasa a exponer un control autenticado y limitado a la propia pantalla. El panel de administración sigue solo en Ingress.

| Ruta | Uso |
| --- | --- |
| `GET /tv/hello` | Identifica HassCast y el rango de API admitido |
| `POST /tv/pair` | Solicita emparejamiento. Devuelve identificador aleatorio y código de 6 dígitos |
| `GET /tv/pair/{id}` | El TV consulta si se aprobó. Entrega el secreto hasta la primera conexión o la caducidad |
| `GET /tv/ws` | Canal autenticado de órdenes y estado |
| `GET /tv/image/{id}/{quality}` | Imágenes de la sesión actual, con token de sesión en cabecera |

Las rutas `/cast/*` siguen iguales. La cuenta atrás usa el HLS actual con su ticket por pantalla.

### Emparejamiento

1. El TV busca `_home-assistant._tcp` por NSD, que Home Assistant ya anuncia, y prueba `GET /tv/hello` en esa IP, puerto 8786. Si no aparece, se escribe la IP y el puerto.
2. El TV solicita emparejamiento y muestra un código de 6 dígitos válido 5 minutos.
3. El administrador abre **Pantallas → Añadir Google TV**, escribe el código, pone nombre y guarda. El panel nunca aprueba solicitudes sin código.
4. El TV recibe su secreto de 256 bits y conecta.

Límites: 5 solicitudes pendientes en total, caducidad de 5 minutos, 10 códigos erróneos por minuto en el panel.

### Seguridad

- Cada conexión usa un reto: el servidor envía un valor aleatorio y el TV responde con HMAC-SHA256. El secreto solo viaja al emparejar.
- Cada TV solo puede controlarse a sí mismo. El servidor ignora cualquier destino recibido y usa la identidad de la conexión.
- Acciones permitidas: `play`, `pause`, `resume`, `next`, `previous`, `stop`, `auto`. Dos permisos independientes por pantalla en el panel: controlar la reproducción y elegir playlists.
- Quitar la pantalla en el panel revoca el secreto y cierra la conexión.
- El tráfico es HTTP en la LAN, como las imágenes actuales. Quien pueda interceptar la red durante el emparejamiento podría copiar el secreto. Se documenta que debe ser una red de confianza.

### Protocolo WebSocket, API 1

- Servidor a TV: `challenge`, `welcome`, `show` (con la siguiente imagen), `countdown`, `stop`, `status` (modo, playlists disponibles, permiso de control), `revoked`, `error`.
- TV a servidor: `auth`, `state` (reposo, mostrando, en pausa, error, más contenido actual), `command`.
- Latido cada 10 s. Sin respuesta en 20 s, la pantalla pasa a `unavailable` y actúa la recuperación existente.
- Un TV con API incompatible muestra qué lado hay que actualizar.

### Panel e integración

- El panel distingue **Google TV** y **Google Cast**. "Confirmada por Cast" pasa a "Confirmada por el TV" donde corresponda.
- La integración recibe un campo nuevo `kinds` y muestra el modelo de dispositivo correcto. El atributo `cast_entity` solo aparece en pantallas Cast. Entidades e identificadores existentes no cambian. Una integración antigua sigue funcionando.
- Aviso en la documentación: un mismo televisor puede aparecer como Cast y como Google TV. Debe usarse uno solo, porque iniciar Cast tapa la app.

## App Google TV (`android/`)

Kotlin, Compose for TV, OkHttp, kotlinx.serialization, Coil y Media3 con HLS. Un solo módulo. `minSdk 26`, `targetSdk 36`. Play exige 34 o más a las apps nuevas de TV. Con 36 se evita el permiso de red local que Android 17 impone al apuntar a 37.

Identificador propuesto: `com.symphonycr.hasscast`. **Es permanente después de la primera subida.**

### Unidades

| Unidad | Responsabilidad |
| --- | --- |
| `discovery` | Buscar Home Assistant y validar `/tv/hello` |
| `pairing` | Solicitud, código y credencial |
| `connection` | WebSocket, autenticación y reconexión con espera de 1 a 30 s |
| `presentation` | Estado de reproducción, sin dependencias de Android, probado en JVM |
| `stage` | Dibujar imágenes con fundido y la cuenta atrás con Media3 |
| `ui` | Bienvenida, código, espera, controles, ajustes |
| `boot` | Autoarranque opcional |
| `demo` | Presentación incluida, sin servidor |

### Comportamiento

- **Imágenes.** Cada orden `show` incluye la siguiente imagen, que se descarga por adelantado. Al recibir `show` se hace un fundido de 400 ms. Las imágenes verticales llevan fondo negro. La app dibuja en la capa de interfaz, que en muchos televisores 4K es de 1080p. Elegir 4K no garantiza 4K reales en la versión 1.
- **Pérdida de red.** Se conserva la última imagen y se reintenta. Tras 60 s aparece un indicador discreto. Al volver, la presentación se incorpora al punto actual.
- **Mando.** Centro y Play/Pausa alternan pausa. Izquierda y derecha cambian de imagen. Arriba o abajo abren el panel local: playlist, volver al horario, detener y ajustes. Atrás cierra el panel y después sale al inicio del TV.
- **Cuenta atrás.** Pausar afecta solo a ese TV y al reanudar salta al directo, porque el motor no admite pausar la emisión compartida.
- **Pantalla encendida.** Se evita el modo ambiente solo durante una presentación en curso. En pausa, espera o reposo se permite.
- **Al salir.** Se detiene el vídeo y se cierra la conexión. No hay servicio en segundo plano.
- **Autoarranque.** Ajuste desactivado por defecto. Requiere el permiso de superposición concedido por el usuario. Si el televisor no ofrece esa pantalla de permiso, el ajuste explica que no está disponible.
- **Apertura desde Home Assistant.** Enlace `hasscast://open`, para usarlo con la integración Android TV Remote en automatizaciones de encendido. Se documenta con un ejemplo.

## Publicación en Google Play

Requisitos comprobados y cómo se cumplen:

| Requisito | Solución |
| --- | --- |
| Revisores sin Home Assistant | **Modo demostración** visible en la bienvenida, con todos los controles e instrucciones en inglés en la consola |
| Actividad leanback, banner 320×180 con nombre, icono | Recursos propios a partir de la marca actual |
| Pantalla táctil no obligatoria | Declarado en el manifiesto |
| AAB, 32 y 64 bits, páginas de 16 KB | Comprobación automática del AAB en cada compilación |
| Navegación completa con mando y Atrás hasta el inicio | Pruebas de interfaz |
| Política de privacidad pública, en ficha y app | Página web en español e inglés |
| Seguridad de los datos | Declarar según el comportamiento real: sin datos enviados al desarrollador |
| Ficha | Textos, capturas reales de TV, banner y gráfico en ambos idiomas |

Orden: prueba interna, prueba en televisores reales y producción. La prueba cerrada de 12 personas durante 14 días está dirigida a cuentas personales nuevas. La consola confirmará que no se pide a esta cuenta.

Firma con Play App Signing. La clave de subida y su contraseña quedan fuera del repositorio. La contraseña la elige el propietario.

Riesgo de marca: el nombre contiene "Cast" y la ficha menciona Home Assistant. La ficha dirá "para Home Assistant", sin logotipos ajenos y con aviso de no afiliación. Google podría pedir un cambio de nombre.

## Pruebas

- **Servidor, pytest:** emparejamiento, caducidad, límites, reto incorrecto, revocación, aislamiento entre televisores, reconexión, TV y Cast en la misma playlist, horarios, imagen temporal y cuenta atrás. Toda la batería actual debe seguir pasando.
- **App, JVM:** estados, protocolo, precarga y reconexión contra un servidor simulado.
- **App, emulador de Google TV:** recorrido de bienvenida, demostración, emparejamiento con el servidor real de HassCast y mando.
- **Contrato:** los mismos mensajes JSON de ejemplo se validan en Python y Kotlin.
- **Televisor real:** 8 horas de reproducción, corte de red, reinicio del servidor, reinicio del TV, autoarranque y cuenta atrás. Sin esto no se pasa a producción.

## Fases

Cada fase termina en algo comprobable.

1. **Protocolo y servidor.** `tv.py`, router, emparejamiento y pruebas. Resultado: un cliente simulado recibe una playlist.
2. **Panel e integración.** Añadir Google TV, tipos de pantalla y textos. Resultado: emparejamiento completo desde el panel.
3. **Base Android.** Proyecto, descubrimiento, emparejamiento y conexión. Resultado: emulador emparejado.
4. **Reproducción.** Imágenes, precarga, cuenta atrás y recuperación. Resultado: TV y Cast simulado comparten playlist.
5. **Control local, demostración, autoarranque e idiomas.** Resultado: app completa en el emulador.
6. **Preparación de Play.** Recursos, privacidad, ficha, AAB firmado y auditoría de cumplimiento.
7. **Prueba interna y televisores reales.** Publicar add-on 0.6.0 antes que la app, porque la app lo necesita.
8. **Producción.** Envío a revisión con confirmación expresa del propietario.

## Riesgos abiertos

- El autoarranque en Google TV no está documentado por Google para televisores. Se valida en la fase 7 y puede quedar limitado a algunos modelos.
- Las reglas de modo ambiente hablan de vídeo o animación iniciados por el usuario y no aclaran las presentaciones de imágenes fijas.
- NSD falla entre VLAN. La entrada manual de IP lo cubre.
