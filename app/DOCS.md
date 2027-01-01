# Primeros pasos

1. Inicia HassCast y activa **Mostrar en la barra lateral**. La programación está desactivada en la primera instalación.
2. En **Biblioteca** arrastra una o varias imágenes o pulsa **Subir imágenes**. Se admiten JPEG, PNG y WebP estáticos de hasta 20 MiB y 32 megapíxeles. Se conservan versiones JPEG de hasta 3840 × 2160 y 1920 × 1080, junto con una miniatura. La transparencia se compone sobre negro. Conserva los originales aparte.
3. En **Playlists** crea una lista y pulsa las miniaturas que quieras añadir. Ordénalas arrastrándolas o con las flechas. La duración mínima es de 5 segundos. Para empezar prueba con 15 segundos. El campo individual vacío hereda la duración general. La lista se repite y la opción aleatoria mezcla el orden al iniciar. En **Transición** y **Velocidad** elige cómo cambia cada imagen en Google TV. Pulsa la muestra para repetirla.
4. En **Pantallas → Añadir Google TV** empareja cada televisor como se explica en [Google TV](#google-tv). Después usa el lápiz o **Configurar varias**. Elige una playlist común o una distinta por pantalla, configura su nombre y resolución, e introduce el mismo nombre de grupo para reunir varias. Puedes guardarlas sin playlist. Guardar no envía contenido. Quitar una pantalla solo elimina su configuración de HassCast.
5. En **Resumen** pulsa reproducir en una tarjeta o usa **Controlar selección**. Verifica los destinos y la entrada física del televisor antes de confirmar. La opción de playlist común sustituye la asignación de los equipos seleccionados. Si eliges la lista asignada a cada equipo, conservan sus listas independientes.
6. Pausa para dejar fija la imagen actual. Con los controles puedes avanzar, retroceder, reanudar, reiniciar, cambiar la lista o detener el envío. Editar una lista manual reinicia su secuencia. Las listas programadas se recalculan según el reloj. Reemplazar una imagen renueva su archivo en la presentación.

## Google TV

La app HassCast para Google TV muestra las presentaciones sin usar Cast. Necesita Android TV 8 o posterior y HassCast 0.6.0 o posterior en Home Assistant.

1. Abre HassCast en el televisor. Busca Home Assistant en la red local y muestra un código de 6 cifras, válido durante 5 minutos. Si no lo encuentra, escribe la IP de Home Assistant y el puerto 8786.
2. En el panel abre **Pantallas → Añadir Google TV**, escribe el código y pon un nombre. Emparejar no inicia la reproducción.
3. Asigna una playlist o añade la pantalla a un horario.

La presentación se ve mientras la app está abierta. Si se pierde la conexión, el televisor conserva la última imagen y vuelve al punto actual al reconectar.

Con el mando, OK pausa o reanuda, izquierda y derecha cambian de imagen, y arriba o abajo abre los controles. Solo afecta a ese televisor. El candado de cada fila en **Pantallas** abre **Permisos del mando**, con dos opciones independientes:

- **Controlar la reproducción** permite pausar, avanzar, detener, iniciar la playlist asignada y volver al horario.
- **Elegir playlists** permite ver la lista y cambiar la que se reproduce.

Para abrir la app al encender el televisor, activa **Ajustes → Abrir al encender el televisor** en la app y concede el permiso que solicita. Algunos modelos no lo ofrecen o solo lo aplican al reiniciar. Home Assistant también puede abrirla con la integración [Android TV Remote](https://www.home-assistant.io/integrations/androidtv_remote/):

```yaml
action: remote.turn_on
target:
  entity_id: remote.sala
data:
  activity: hasscast://open
```

La conexión local no va cifrada. Usa una red de confianza y no publiques el puerto 8786 en Internet. Consulta la [política de privacidad](https://github.com/NaturalDevCR/HassCast/blob/main/docs/privacidad.md). Quitar la pantalla en el panel anula la credencial del televisor.

### Pasar de Google Cast a Google TV

Las pantallas Cast ya configuradas funcionan en la versión 0.6 y se retirarán en la siguiente. Para cambiar un televisor, instala la app, emparéjalo, asígnale la misma playlist, añádelo a sus horarios y quita la pantalla Cast. No uses ambas a la vez en el mismo televisor, porque iniciar Cast tapa la app.

## Fin de año

1. Abre **Fin de año**. Elige la zona de Home Assistant o una zona IANA como `America/Costa_Rica`. Esta elección se guarda para todas las pantallas de la cuenta atrás y es independiente del calendario semanal. Comprueba el año de destino debajo de la animación.
2. Elige el cielo nocturno o sube una imagen a la biblioteca y selecciónala. El fondo se recorta a 16∶9 y se oscurece para leer el reloj. Puedes cambiar el saludo de medianoche.
3. Pulsa **Simular medianoche** para ver los últimos segundos y los fuegos artificiales. Pulsa **Ver hora real** para salir de la simulación. La vista previa, la simulación y **Guardar cuenta atrás** funcionan sin televisores.
4. Guarda los cambios. Para empezar más tarde usa **Programar inicio**. Para empezar ahora, en **Emisión inmediata** pulsa **Elegir pantallas**, marca los destinos y confirma con **Emitir en selección**. Ambas opciones pueden encender los televisores o cambiar la entrada al empezar.
5. A medianoche aparece el saludo durante dos minutos. Después vuelve la presentación anterior o la agenda vigente, o se detiene la emisión si no corresponde ninguna. **Finalizar** permite volver antes. **Detener** interrumpe también la presentación y suspende el horario activo. El reinicio de la app interrumpe la cuenta atrás manual.

El vídeo se genera localmente. Al iniciar, HassCast mide el rendimiento del codificador y selecciona 1280 × 720 a 24 fps, 960 × 540 a 15 fps o 640 × 360 a 10 fps. El perfil se mantiene durante toda la emisión. La app prepara hasta cinco segundos de vídeo por adelantado. Durante la emisión, la vista previa del panel baja a 4 fps para reservar recursos para los televisores. Se comparte un codificador entre todos los destinos. La emisión consume CPU y ancho de banda por receptor. Prueba con tiempo suficiente. Si el reloj del TV se retrasa, ajusta **Adelanto del vídeo en TV** de 0 a 30 segundos antes de emitir. La latencia del búfer puede variar entre receptores. La vista previa no aplica ese adelanto. El adelanto solo hace falta en las pantallas Cast. La app de Google TV corrige el retraso por sí sola.

### Programar el inicio de fin de año

1. En **Fin de año**, si aún no hay pantallas guardadas, pulsa **Configurar pantallas**. Marca los televisores que quieras tener disponibles y guarda la selección. Puedes dejarlos sin playlist.
2. Guarda la personalización de la cuenta atrás y pulsa **Programar inicio**. Elige una fecha y hora futuras, anteriores a la medianoche indicada. La propuesta inicial es el 31 de diciembre a las 23:50. Comprueba la zona que se muestra en el formulario.
3. Marca uno o varios televisores y pulsa **Confirmar programación**. Ningún destino está marcado de antemano. Revisa la fecha, la hora y los nombres en **Inicio programado**. Puedes cerrar el navegador.
4. Para cambiar la fecha, la hora o los destinos, pulsa **Editar inicio**. Para dejarlo sin efecto, pulsa **Cancelar inicio** y confirma. Si quieres cambiar la zona, cancela el inicio y vuelve a programarlo después de guardar la nueva zona.

La app admite un inicio único para el próximo Año Nuevo. Se guarda localmente y funciona incluso con los horarios semanales suspendidos. El interruptor de la agenda semanal solo afecta a las playlists. El inicio también aparece en **Programación**. La animación usa el último saludo y fondo guardados. La zona queda fijada al confirmar el inicio.

Si la app se reinicia después de la hora de inicio, recupera la emisión antes de medianoche. Si ya pasó la medianoche, omite un inicio pendiente. Un receptor que esté reproduciendo contenido ajeno a HassCast queda fuera de la emisión. Usa **Finalizar** para volver antes a la presentación anterior o al horario vigente. No se vuelve a iniciar en esas pantallas. Puedes comprobar el resultado en **Monitoreo**.

## Monitoreo

Durante una cuenta atrás, cada pantalla muestra la resolución y los fotogramas por segundo del vídeo generado. La **reserva del servidor** indica cuántos segundos están listos para publicarse. Si se agota y aparece retraso del codificador de forma continua, revisa la carga del servidor. Si la reserva es estable pero pasan varios segundos entre solicitudes, revisa la red y el receptor. El receptor puede descargar varios segmentos juntos. Estas métricas no miden los fotogramas que muestra el panel físico. El ajuste de adelanto solo compensa un retraso constante del reloj.

**Ver historial** filtra por pantalla. Puedes elegir reproducción, errores, recuperaciones, sesiones o controles. La base local conserva los 20 000 eventos más recientes desde la actualización, incluidos nombres de pantallas y contenidos. La hora se muestra en la zona de Home Assistant. Una fila de reproducción registra el intento, la primera descarga solicitada y la confirmación de Cast cuando está disponible. El último error histórico puede permanecer tras la recuperación.

El desfase en milisegundos compara la posición prevista en el bucle con la primera entidad Cast en orden alfabético entre las pantallas de la misma playlist. Un valor positivo significa adelanto. Con diferencias superiores a 250 ms, pausas distintas u órdenes diferentes, revisa el grupo y usa **Sincronizar grupo**. La confirmación de la misma imagen requiere además que los receptores informen de esa imagen. En vídeo directo no se mide el desfase físico.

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
- Si aparece contenido ajeno, HassCast cede la pantalla y omite el resto de esa franja. Puedes retomar la presentación con **Volver al horario** cuando esté libre. Para evitar que una interrupción del receptor se interprete como un fallo recuperable, usa **Detener** desde HassCast antes de cambiar de entrada. El logotipo que Home Assistant muestra al encender un Cast no cuenta como contenido ajeno. Cast no indica si hay contenido en otra entrada física.

## Red y diagnóstico

- Añade los receptores en la integración Google Cast de Home Assistant. En Pantallas, pulsa actualizar para volver a consultar las entidades. Solo aparecen entidades media_player de Cast. Algunos receptores pueden ser solo de audio.
- En **Configuración** comprueba la IPv4 detectada. Si hace falta indica la IP LAN de Home Assistant OS. El puerto publicado es TCP 8786. Si lo cambias en Red de la app, ajusta también el puerto externo en HassCast. Entre VLAN, permite a los televisores llegar a esa IP y puerto. Mantén el puerto fuera de Internet. No requiere publicar el panel.
- El puerto multimedia sirve por HTTP imágenes mediante URLs aleatorias de cinco minutos. Durante la cuenta atrás también sirve un índice HLS y segmentos temporales de vídeo con una URL aleatoria por pantalla válida durante la emisión. Quien conozca una URL puede consultar esa imagen durante ese plazo. Usa una red de confianza. Home Assistant puede registrar la URL temporal en el historial del reproductor. El token de Supervisor solo se usa en el backend. El mismo puerto admite la conexión de los Google TV emparejados. Cada uno usa una credencial propia que se anula al quitar la pantalla. La conexión es HTTP sin cifrar, igual que las imágenes.
- **Cast inactivo** describe la sesión Cast y no permite saber si el TV muestra otra entrada. **Estimada** refleja el reloj local. **Descarga solicitada** significa que se recibió una petición del JPEG. **Confirmada por Cast** requiere que Home Assistant informe de la URL esperada y de reproducción o pausa. Ninguna señal comprueba el panel físico.
- Las presentaciones manuales no se reinician automáticamente al arrancar la app. La recuperación de las sesiones programadas depende del interruptor general, los horarios habilitados y las excepciones manuales.

## Integración con Home Assistant

Para usar las entidades de HassCast y sus acciones en automatizaciones, descarga también la integración desde HACS o Marketplace como repositorio personalizado. Consulta la [guía de instalación y ejemplos](https://github.com/NaturalDevCR/HassCast/blob/main/docs/integracion.md). Instalar la integración no asocia televisores ni inicia reproducciones.

## Actualizaciones

Haz una copia de seguridad de la app antes de actualizar. En la tienda de aplicaciones busca actualizaciones y abre la ficha de HassCast para actualizar. El catálogo se guarda en /data/hasscast.db. Desinstalar la app puede borrar estos datos.
