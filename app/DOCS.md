# Primeros pasos

1. Inicia HassCast y activa **Mostrar en la barra lateral**. La programación está desactivada en la primera instalación.
2. En **Biblioteca** arrastra una o varias imágenes o pulsa **Subir imágenes**. Se admiten JPEG, PNG y WebP estáticos de hasta 20 MiB y 32 megapíxeles. Se conservan versiones JPEG de hasta 3840 × 2160 y 1920 × 1080, junto con una miniatura. La transparencia se compone sobre negro. Conserva los originales aparte.
3. En **Playlists** crea una lista y pulsa las miniaturas que quieras añadir. Ordénalas arrastrándolas o con las flechas. La duración mínima es de 5 segundos. Para empezar prueba con 15 segundos. El campo individual vacío hereda la duración general. La lista se repite y la opción aleatoria mezcla el orden al iniciar.
4. En **Pantallas → Elegir pantallas** marca uno o varios dispositivos Google Cast. Elige una playlist común o una distinta por pantalla, configura su nombre y resolución, e introduce el mismo nombre de grupo para reunir varias. Puedes guardarlas sin playlist. Guardar no envía contenido. Quitar una pantalla solo elimina su configuración de HassCast.
5. En **Resumen** pulsa reproducir en una tarjeta o usa **Controlar selección**. Verifica los destinos y la entrada física del televisor antes de confirmar. La opción de playlist común sustituye la asignación de los equipos seleccionados. Si eliges la lista asignada a cada equipo, conservan sus listas independientes.
6. Pausa para dejar fija la imagen actual. Con los controles puedes avanzar, retroceder, reanudar, reiniciar, cambiar la lista o detener el envío. Editar una lista manual reinicia su secuencia. Las listas programadas se recalculan según el reloj. Reemplazar una imagen renueva su archivo en la presentación.

## Programación semanal

La actualización desde 0.1.0 conserva los datos y deja la programación general desactivada. Puedes preparar los horarios sin enviar contenido mientras el interruptor general esté apagado.

1. Prepara las playlists y guarda las pantallas en **Pantallas**.
2. En **Programación → Nuevo horario**, elige una frecuencia y la playlist. **Semanal** usa los días de inicio seleccionados. **Fecha concreta** solo se aplica una vez. **Predeterminada** rellena todos los huecos, incluidas las noches. Sin lista predeterminada, HassCast detiene su presentación al terminar la última franja.
3. Elige las horas según la zona horaria que muestra el panel. HassCast la obtiene de Home Assistant y espera si todavía no puede verificarla al arrancar. La hora final queda excluida. Un horario del viernes de 22:00 a 02:00 termina el sábado. Inicio y fin deben ser distintos.
4. Define la prioridad de 0 a 100. En cada pantalla gana el valor más alto entre las franjas activas. A igual prioridad gana la que empezó más tarde y, en último término, la creada más recientemente. Las listas predeterminadas siempre quedan por debajo de cualquier franja.
5. Marca las pantallas. **Marcar grupo** selecciona los miembros actuales. La lista de destinos queda guardada y puedes editarla si el grupo cambia.
6. Marca **Habilitar este horario** y guarda. Revisa el calendario y los destinos antes de pulsar **Activar programación**. Confirma solo cuando los TV estén disponibles. Una franja en curso puede empezar inmediatamente, también al editarla o reactivar la programación. Con el interruptor general activo, la agenda se recupera tras reiniciar la app.

Para editar una franja pulsa su bloque en el calendario. También puedes pausar, habilitar o quitar un horario en la lista inferior. Una playlist o una pantalla usada en un horario debe retirarse de ese horario antes de eliminarla.

## Sincronización y recuperación

- Una franja calcula la imagen correspondiente al tiempo transcurrido desde su inicio. Al volver de una prioridad superior o de una desconexión, la presentación se incorpora al punto actual, sin repetir los pasos omitidos. La mezcla aleatoria es compartida para la misma playlist y hora de inicio. Las listas predeterminadas usan una referencia temporal común continua.
- Para corregir una diferencia manualmente ve a **Resumen → Controlar selección** y marca dos o más pantallas que ya tengan activa la misma playlist. **Sincronizar con la primera seleccionada** copia la posición, el orden y la pausa de la primera marcada en el orden visible. No cambia los destinos de los horarios. El receptor y la red aún pueden introducir desfase.
- **Pausar**, avanzar y retroceder afectan a la sesión actual. Si inicias o detienes manualmente con la programación general activa, esa pantalla queda fuera de la agenda hasta pulsar **Volver al horario** en su tarjeta. Esta excepción persiste tras reiniciar. Sin franja aplicable, volver al horario detiene la presentación manual. Desactivar la programación general detiene solo las sesiones programadas.
- Si falla la conexión o la entrega, se vuelve a intentar con esperas de 5, 10, 20, 40 y hasta 60 segundos. Si la franja termina durante una desconexión, se comprueba la sesión al reconectar antes de detener únicamente contenido de HassCast. Los controles y el resumen distinguen el contenido previsto del confirmado por Cast.
- Si aparece contenido ajeno, HassCast cede la pantalla y omite el resto de esa franja. Puedes retomar la presentación con **Volver al horario** cuando esté libre. Para evitar que una interrupción del receptor se interprete como un fallo recuperable, usa **Detener** desde HassCast antes de cambiar de entrada. Cast no indica si hay contenido en otra entrada física.

## Red y diagnóstico

- Añade los receptores en la integración Google Cast de Home Assistant. En Pantallas, pulsa actualizar para volver a consultar las entidades. Solo aparecen entidades media_player de Cast. Algunos receptores pueden ser solo de audio.
- En **Configuración** comprueba la IPv4 detectada. Si hace falta indica la IP LAN de Home Assistant OS. El puerto publicado es TCP 8786. Si lo cambias en Red de la app, ajusta también el puerto externo en HassCast. Entre VLAN, permite a los televisores llegar a esa IP y puerto. Mantén el puerto fuera de Internet. No requiere publicar el panel.
- El puerto de imágenes sirve por HTTP archivos individuales mediante URLs aleatorias de cinco minutos. Quien conozca una URL puede consultar esa imagen durante ese plazo. Usa una red de confianza. Home Assistant puede registrar la URL temporal en el historial del reproductor. El token de Supervisor solo se usa en el backend.
- **Cast inactivo** describe la sesión Cast y no permite saber si el TV muestra otra entrada. **Estimada** refleja el reloj local. **Descarga solicitada** significa que se recibió una petición del JPEG. **Confirmada por Cast** requiere que Home Assistant informe de la URL esperada y de reproducción o pausa. Ninguna señal comprueba el panel físico.
- Las presentaciones manuales no se reinician automáticamente al arrancar la app. La recuperación de las sesiones programadas depende del interruptor general, los horarios habilitados y las excepciones manuales.

## Integración con Home Assistant

Para usar las entidades de HassCast y sus acciones en automatizaciones, descarga también la integración desde HACS o Marketplace como repositorio personalizado. Consulta la [guía de instalación y ejemplos](https://github.com/NaturalDevCR/HassCast/blob/main/docs/integracion.md). Instalar la integración no asocia televisores ni inicia reproducciones.

## Actualizaciones

Haz una copia de seguridad de la app antes de actualizar. En la tienda de aplicaciones busca actualizaciones y abre la ficha de HassCast para actualizar. El catálogo se guarda en /data/hasscast.db. Desinstalar la app puede borrar estos datos.
