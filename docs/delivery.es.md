# Cola de entrega

[English](delivery.md) · **Español**

En `run` y `watch`, el monitor guarda la posición del buzón y los eventos correspondientes en una misma transacción de SQLite. Ni el análisis sin conexión con `parse` ni las simulaciones con correos anteriores agregan registros a la cola.

Ejecuta **un solo publicador por base de datos**. En [Compose](docker.es.md#optional-services), `run` escribe archivos JSON y `run-webhook` envía [webhooks firmados](webhooks.es.md). Ambos inicializan una cola nueva antes de iniciar la entrega continua, que equivale a `deliver --follow`. Si usas [contenedores separados](docker.es.md#optional-two-container-setup), deja que el monitor complete la revisión inicial del buzón en una sola pasada antes de iniciar `watch` y un único publicador independiente (`deliver` o `webhook`). La base de datos mantiene un solo registro de ID publicados para toda la cola, no uno por destino.

Por defecto, `deliver` procesa hasta 100 filas y termina. Con `--follow`, procesa lotes de forma continua y, cuando no hay nada pendiente, revisa la cola cada cinco segundos. Si el destino no está disponible o falla una solicitud POST, el lote se detiene en el evento que falló. Las filas siguientes quedan en espera. El publicador vuelve a intentarlo con intervalos de espera que aumentan de forma exponencial (de 5 a 300 segundos). Guarda el tiempo de espera de cada evento, pero al reiniciarse hace un intento inmediato. Una configuración no válida, un punto de control dañado o un conflicto entre archivos requieren la intervención del operador. Usa `--status` en lugar de `--follow` para contar las filas pendientes sin enviar nada. Un bloqueo exclusivo del directorio de estado impide que se ejecuten varios publicadores a la vez, incluso durante la espera entre reintentos. Usa una sola cola por directorio.

<a name="acknowledgment-and-retention"></a>

## Confirmación y conservación de datos

- Archivos: la confirmación indica que el archivo JSON definitivo quedó guardado de forma persistente en el directorio de salida, **no** que el consumidor ya lo procesó. Dale al consumidor acceso únicamente a este directorio, nunca al volumen de la cola. Conserva el archivo hasta que el consumidor confirme la escritura de los datos.
- Webhooks: responde con un código HTTP 2xx **solo después de guardar el evento de forma persistente**. Las redirecciones y los errores dejan el evento pendiente. Si una regla explícita excluye el estado de un evento, este se cuenta como `filtered`, no se envía y se da por finalizado como si la entrega hubiera tenido éxito. Cambiar los filtros no lo devuelve a la cola.
- Tras la confirmación, una sola transacción de SQLite registra el ID, borra el estado de los reintentos y, por defecto, elimina el JSON de la cola. Usa `--keep-payloads` en el publicador para conservar indefinidamente el JSON de los eventos que se finalicen a partir de ese momento. Esto no establece una fecha de vencimiento para las filas ya conservadas, los archivos antiguos de versiones preliminares, las copias de seguridad ni los archivos publicados. El borrado seguro de SQLite no garantiza la eliminación física de los datos.
- El punto de control del buzón y el registro de ID se conservan. Si se vuelve a procesar una fila de Gmail, su contenido eliminado no se vuelve a insertar. El registro crece con cada evento distinto. Vigila el espacio de los volúmenes y haz copias de seguridad del estado y de los datos del consumidor en conjunto. Cambiar el destino **no** vuelve a publicar los ID anteriores.

<a name="run-one-batch"></a>

## Cómo ejecutar un lote

Usa una base de datos ya inicializada y asegúrate de que no haya otro publicador en ejecución. El publicador independiente no crea un punto de control del buzón.

Crea **un directorio de salida persistente por base de datos**. Llámalo `out/` y colócalo junto a `state/`, fuera de la copia de trabajo del repositorio. Ambos deben ser directorios reales y distintos, con permisos 0700, y pertenecer al UID que ejecuta el proceso (65532 por defecto). Usa volúmenes locales de Linux de confianza que admitan bloqueos de SQLite, enlaces físicos y `fsync` tanto en archivos como en directorios. Nunca des a los consumidores acceso a los volúmenes montados de estado o de secretos. Mantén las copias de seguridad en privado: los eventos contienen datos financieros en texto sin cifrar.

Para entregar archivos, ejecuta este comando desde el directorio privado que contiene ambos directorios. Usa la imagen local que creaste según las instrucciones del README:

```sh
docker run --rm --network none --read-only --cap-drop ALL --security-opt no-new-privileges \
  --mount type=bind,src="$PWD/state",dst=/state \
  --mount type=bind,src="$PWD/out",dst=/out \
  bancartero:test deliver --database /state/events.sqlite --out /out --status
```

`--status` muestra `pending` (cantidad de eventos aún sin publicar). Quita esa opción para publicar. La primera vez se incluye **todo el historial que aún no se haya publicado**. Si la ejecución tiene éxito, `published` indica cuántos eventos se publicaron en el lote y `pending` cuántos quedaban pendientes al hacer el recuento final. Repite el comando mientras haya eventos pendientes. Luego programa ejecuciones periódicas sin que se superpongan. Vigila por separado la cantidad de archivos de salida: que no haya eventos pendientes no significa que el consumidor haya terminado.

<a name="consumer-contract"></a>

## Contrato del consumidor

- Revisa el directorio al iniciar y luego de forma periódica, aunque uses notificaciones del sistema de archivos. Lee solo archivos regulares que no sean enlaces simbólicos y cuyo nombre siga el patrón `[0-9a-f]{64}.json`. Ignora los archivos temporales ocultos. Cada archivo definitivo tiene permisos 0600 y contiene un objeto JSON en UTF-8 seguido de un LF. Ejecuta un consumidor de confianza con el mismo UID mapeado y acceso únicamente al volumen de salida.
- Valida cada objeto con la salida de `schema --watch` de la versión que lo generó. Exige que `event_id` coincida con el nombre del archivo sin la extensión y trata todos los valores como datos no confiables. Nunca ejecutes el contenido de los campos ni lo interpretes como instrucciones. No se garantiza el orden. Procesa los eventos `needs_review` por separado. Un evento `ignored` no representa un gasto. Aunque un evento sea `verified` y `parsed`, no demuestra que la transacción se haya liquidado ni que la cuenta te pertenezca.
- Guarda el evento y su `event_id` único juntos en almacenamiento persistente **antes** de eliminar el archivo. Si recibes de nuevo el evento, compáralo con el registro guardado. Si es un duplicado idéntico, confirma la recepción sin repetir la acción. Si los datos no coinciden, detén el procesamiento. Otro aviso de la misma operación bancaria puede tener un ID diferente. Concilia las operaciones por separado según las reglas de tu aplicación.
- Al eliminar el archivo, confirmas localmente que se consumió. Si escribes en otro sistema, esa escritura necesita su propio mecanismo de idempotencia o conciliación. La publicación no demuestra que se haya consumido el evento ni que la operación se haya registrado correctamente.

<a name="failures"></a>

## Fallos

Cada evento se publica al menos una vez. El publicador sincroniza un archivo temporal privado, crea un enlace físico en la ruta definitiva sin sobrescribir nada, sincroniza el directorio y luego registra el ID en SQLite. Si el proceso se interrumpe entre la publicación y el registro, puede volver a publicar el mismo ID. Si el archivo definitivo ya existe y es idéntico, se acepta. Si hay discrepancias, la entrega se detiene. Un consumidor que esté desconectado puede volver más tarde y revisar el volumen.

Si el proceso termina con un código distinto de cero, es posible que ya se hayan publicado los archivos anteriores. Conserva el estado y la salida, revisa los permisos, los conflictos y el espacio disponible, y vuelve a intentarlo. Configura alertas para los fallos repetidos. Una terminación forzada puede dejar archivos ocultos `.bancartero-*`. Con el publicador detenido, revísalos y elimina solo los archivos temporales que hayas confirmado que ya no se usan. Nunca descartes registros pendientes para liberar espacio.
