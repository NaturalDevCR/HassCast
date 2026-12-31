# Primeros pasos

1. Inicia HassCast y activa **Mostrar en la barra lateral**. El arranque de la app no inicia ninguna presentación.
2. En **Biblioteca** arrastra una o varias imágenes o pulsa **Subir imágenes**. Se admiten JPEG, PNG y WebP estáticos de hasta 20 MiB y 32 megapíxeles. Se conservan versiones JPEG de hasta 3840 × 2160 y 1920 × 1080, junto con una miniatura. La transparencia se compone sobre negro. Conserva los originales aparte.
3. En **Playlists** crea una lista y pulsa las miniaturas que quieras añadir. Ordénalas arrastrándolas o con las flechas. La duración mínima es de 5 segundos. Para empezar prueba con 15 segundos. El campo individual vacío hereda la duración general. La lista se repite y la opción aleatoria mezcla el orden al iniciar.
4. En **Pantallas → Elegir pantallas** marca uno o varios dispositivos Google Cast. Elige una playlist común o una distinta por pantalla, configura su nombre y resolución, e introduce el mismo nombre de grupo para reunir varias. Puedes guardarlas sin playlist. Guardar no envía contenido. Quitar una pantalla solo elimina su configuración de HassCast.
5. En **Resumen** pulsa reproducir en una tarjeta o usa **Controlar selección**. Verifica los destinos y la entrada física del televisor antes de confirmar. La opción de playlist común sustituye la asignación de los equipos seleccionados. Si eliges la lista asignada a cada equipo, conservan sus listas independientes.
6. Pausa para dejar fija la imagen actual. Con los controles puedes avanzar, retroceder, reanudar, reiniciar, cambiar la lista o detener el envío. Guardar cambios en una playlist activa reinicia su secuencia. Reemplazar una imagen renueva su archivo en la presentación.

## Red y diagnóstico

- Añade los receptores en la integración Google Cast de Home Assistant. En Pantallas, pulsa actualizar para volver a consultar las entidades. Solo aparecen entidades media_player de Cast. Algunos receptores pueden ser solo de audio.
- En **Configuración** comprueba la IPv4 detectada. Si hace falta indica la IP LAN de Home Assistant OS. El puerto publicado es TCP 8786. Si lo cambias en Red de la app, ajusta también el puerto externo en HassCast. Entre VLAN, permite a los televisores llegar a esa IP y puerto. Mantén el puerto fuera de Internet. No requiere publicar el panel.
- El puerto de imágenes sirve por HTTP archivos individuales mediante URLs aleatorias de cinco minutos. Quien conozca una URL puede consultar esa imagen durante ese plazo. Usa una red de confianza. Home Assistant puede registrar la URL temporal en el historial del reproductor. El token de Supervisor solo se usa en el backend.
- **Cast inactivo** describe la sesión Cast y no permite saber si el TV muestra otra entrada. **Estimada** refleja el reloj local. **Descarga solicitada** significa que se recibió una petición del JPEG. **Confirmada por Cast** requiere que Home Assistant informe de la URL esperada y de reproducción o pausa. Ninguna señal comprueba el panel físico.
- Si otro contenido está activo, HassCast interrumpe su propio envío. Si el receptor queda desconectado, vuelve a consultar su estado y trata de incorporarlo al punto actual de la lista al recuperarse. Una sesión cerrada explícitamente puede requerir pulsar reproducir otra vez. Al reiniciar la app se mantienen los datos y se requiere un nuevo inicio manual.

## Actualizaciones

Haz una copia de seguridad de la app antes de actualizar. En la tienda de aplicaciones busca actualizaciones y abre la ficha de HassCast para actualizar. El catálogo se guarda en /data/hasscast.db. Desinstalar la app puede borrar estos datos.
