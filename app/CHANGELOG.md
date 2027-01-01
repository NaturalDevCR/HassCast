## 0.6.0

- Google TV es ahora el modo principal. Instala la app HassCast en el televisor y emparéjalo con un código de 6 cifras desde **Pantallas → Añadir Google TV**.
- **Google Cast se retira en dos pasos.** Las pantallas Cast ya configuradas siguen funcionando en esta versión, pero no se pueden añadir otras. La siguiente versión dejará de admitirlas.
- Transiciones por playlist: corte, fundido, deslizar, barrido o acercar, con cuatro velocidades y una muestra en el editor. Se aplican en Google TV. Las playlists existentes usan un fundido.
- **Permisos del mando** por televisor. Controlar la reproducción y elegir playlists se permiten por separado. Cada televisor solo actúa sobre su propia presentación.
- En Google TV la cuenta atrás sigue el reloj del servidor sin ajustar el adelanto.
- Usa el mismo puerto multimedia, 8786. La integración 0.5.0 identifica las pantallas Google TV. Las versiones anteriores siguen funcionando.

## 0.5.2

- Corrige el aviso «Otro contenido activo» cuando el televisor solo muestra el logotipo que Home Assistant envía al encender un Cast. HassCast lo considera una pantalla libre y puede iniciar o recuperar la presentación.
- El contenido de otras aplicaciones sigue protegido. Es compatible con la integración HACS 0.4.0.

## 0.5.1

- Corrige saltos del reloj cuando el servidor tarda en preparar el vídeo de la cuenta atrás.
- Prepara hasta cinco segundos de vídeo por adelantado y ajusta resolución y frecuencia al iniciar la emisión según el rendimiento del codificador.
- Monitoreo muestra la calidad de emisión, la reserva de vídeo en el servidor y los intervalos entre solicitudes del receptor.
- Se reduce el consumo de la vista previa mientras se emite. Sigue siendo compatible con la integración HACS 0.4.0.

## 0.5.0

- Inicio único de la cuenta atrás desde **Fin de año**, con fecha, hora y selección de uno o varios televisores. Se usa la zona horaria de la cuenta atrás.
- Resumen, edición y cancelación del inicio programado. La agenda semanal se controla por separado.
- Recuperación al reiniciar la app antes de medianoche. Se respetan las paradas manuales y el contenido ajeno.
- La actualización deja el inicio sin programar. Es compatible con la integración de HACS 0.4.0 y no requiere reiniciar Core.

## 0.4.0

- Monitoreo de pantallas con historial local filtrable, solicitudes de descarga, confirmaciones, errores, recuperaciones y desfase entre presentaciones.
- Cuenta atrás de fin de año con animación, fondo de la biblioteca, saludo, zona horaria independiente y simulación sin emitir.
- Vídeo local compartido por las pantallas elegidas, con ajuste de latencia y retorno a la presentación anterior.
- Dos sensores de diagnóstico por pantalla y acciones para iniciar y finalizar la cuenta atrás. Actualiza también la integración en HACS o Marketplace.

## 0.3.0

- Integración personalizada instalable mediante el repositorio de HACS o Marketplace y configurable desde Home Assistant.
- Descubrimiento por Supervisor y conexión interna autenticada.
- Cinco entidades generales y cinco por pantalla configurada.
- Once acciones para automatizaciones, con sincronización de grupo y avisos temporales con retorno a la presentación.

## 0.2.0

- Calendario semanal con fechas específicas, franjas nocturnas, prioridades, selección múltiple y playlists predeterminadas por pantalla.
- Zona horaria de Home Assistant y programación desactivada al actualizar desde 0.1.0.
- Reloj compartido, orden aleatorio reproducible y resincronización de pantallas en marcha.
- Reintentos progresivos, recuperación de sesiones programadas y protección de contenido ajeno.
- Pausa de la programación por pantalla al tomar el control manual y opción de volver al horario.

## 0.1.0

Primera versión de HassCast con biblioteca local, playlists, selección múltiple de pantallas, grupos, controles Cast y panel en español mediante Ingress.
