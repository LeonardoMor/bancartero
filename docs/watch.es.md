# Monitor de Gmail de solo lectura

[English](watch.md) · **Español**

`parse`, `schema` y `banks` siguen funcionando sin conexión. Solo `watch` y `run` abren conexiones IMAP. El monitor independiente pone los eventos en cola sin reenviarlos. `run` añade un publicador. Ninguno de los dos envía correos, se comunica con bancos ni escribe en un presupuesto. No hay ningún servicio a la escucha de conexiones entrantes. Autoriza el acceso al buzón por separado de la instalación de la imagen.

<a name="setup"></a>

## Configuración

Crea la imagen según las instrucciones del README. Usa [config.example.toml](../config.example.toml) como punto de partida. El único proveedor compatible es Gmail en `imap.gmail.com:993`, mediante TLS con verificación del certificado. Usa una cuenta que permita contraseñas de aplicación para IMAP. No se ha implementado OAuth. Una contraseña de aplicación puede conceder más acceso del que usa el monitor. No la incluyas en la configuración, los argumentos de un comando, una variable de entorno, el contexto de compilación de la imagen ni Git.

Prepara un directorio privado fuera de la copia de trabajo del repositorio con `config.toml`, `gmail` y un directorio `state/` vacío. La imagen se ejecuta con UID y GID 65532. Ten en cuenta la asignación de identificadores en los espacios de nombres de usuario. Monta un archivo regular que contenga únicamente la contraseña de aplicación (sin espacios entre grupos de caracteres y con un LF final opcional). El archivo debe pertenecer al usuario que ejecuta el proceso y tener permisos 0400 o 0600. Dale a ese usuario acceso exclusivo a `state/` (0700). Protege el volumen y las copias de seguridad: SQLite guarda información financiera en texto sin cifrar. No compartas una base de datos entre varios monitores.

Si quieres usar un solo contenedor con entrega, sigue las instrucciones de la [configuración combinada](docker.es.md#optional-services). Si usas dos contenedores, [inicializa primero el punto de control](docker.es.md#optional-two-container-setup). Para **monitorear el buzón sin entregar eventos** con la imagen de prueba local, ejecuta este comando desde el directorio privado solo después de obtener autorización:

```sh
docker run --rm --read-only --cap-drop ALL --security-opt no-new-privileges \
  --mount type=bind,src="$PWD/config.toml",dst=/config.toml,readonly \
  --mount type=bind,src="$PWD/gmail",dst=/run/secrets/gmail,readonly \
  --mount type=bind,src="$PWD/state",dst=/state \
  bancartero:test watch --config /config.toml
```

- Por defecto, la primera vez que el monitor se inicializa correctamente, toma como punto de partida el final actual del buzón. En conexiones posteriores, se pone al día a partir del UID guardado y luego usa IDLE con un límite de espera o hace consultas periódicas. Selecciona el nombre exacto del buzón. Con `[Gmail]/All Mail` evitas limitar la selección a los correos sin leer o a los de una sola etiqueta. Si el buzón está en otro idioma, puede que necesites otro nombre. No puedes recuperar desde ese buzón los correos eliminados ni los que estén fuera de él.
- Agrega `--once` para revisar el buzón una vez, guardar el punto de control y salir. Si el estado está vacío, el monitor establece un punto de partida, pero **no** importa el historial. Conserva ese estado en las siguientes ejecuciones.
- Como alternativa, agrega `--dry-run --uids 101:110` para revisar un intervalo explícito de hasta 500 UID del buzón, incluidos ambos extremos. No uses números de secuencia ni los ID de la versión web de Gmail. Esta opción se conecta al buzón y lee correos, pero nunca abre la base de datos. Solo muestra recuentos. No des por hecho que los UID se conservarán si se restablece el buzón.
- `interval` admite entre 5 y 1500 segundos. El valor predeterminado es de 1500 segundos (25 minutos), lo que deja un margen de seguridad por debajo de los 29 minutos que recomienda el RFC 2177. Con IDLE, una notificación activa el monitor de inmediato. El intervalo limita el tiempo que espera antes de buscar cambios que hayan pasado inadvertidos y renovar IDLE. Sin IDLE, el monitor consulta el buzón cada vez que se cumple ese intervalo.
- Una notificación no identifica un mensaje. Si `UIDNEXT` no ha avanzado desde la última revisión completa, el monitor no descarga ningún mensaje. Solo envía a la salida estándar los totales por estado. Estos reflejan lo que el monitor observó, no la cantidad de operaciones financieras distintas.

<a name="matching-a-gmail-message-to-a-watcher-event"></a>

## Cómo vincular un mensaje de Gmail con un evento del monitor

Si tienes autorización por separado para hacer una revisión, usa el mismo buzón en modo de solo lectura. Obtén `X-GM-MSGID` (no `Message-ID`, el ID de la conversación ni el UID de IMAP). Para cada fila candidata, haz el siguiente cálculo con enteros decimales en ASCII, valores hexadecimales en minúsculas, un único byte NUL y sin salto de línea:

```python
from hashlib import sha256

message_key = sha256(f"gmail:{gmail_message_id}".encode("ascii")).hexdigest()
event_id = sha256(f"{message_key}\0{row_index}".encode("ascii")).hexdigest()
```

`row_index` empieza en cero y sigue el orden de los eventos del mensaje original, incluidas las filas ignoradas y las que requieren revisión. Compara el ID **completo** del evento con el del comprobante guardado. Exige que haya una sola coincidencia y vuelve a verificar UIDVALIDITY y el ID de Gmail asociado al UID antes de usar `BODY.PEEK`. Nunca uses en su lugar una fecha y hora cercana, el asunto, el monto, un prefijo del ID ni el ID que genera `parse` sin conexión. Una coincidencia identifica el origen del evento, pero no demuestra que la transacción sea confiable, se haya liquidado o sea única. Mantén en privado los identificadores y el contenido de los mensajes.

<a name="safety-and-recovery"></a>

## Seguridad y recuperación

Usa un buzón solo si confías tanto en el servicio que recibe el correo como en todos los que pueden escribir en él. Los datos de autenticación que agrega el receptor no constituyen una verificación criptográfica independiente. En particular, quien pueda importar mensajes arbitrarios al buzón podría falsificar todo el rastro de entrega. Autenticar al remitente no demuestra que la transacción esté autorizada, que la cuenta te pertenezca, que el monto sea correcto, que la transacción se haya liquidado ni que el análisis sea exacto. No registres una operación solo porque confías en el remitente.

Las plantillas se seleccionan por la dirección exacta del remitente. Si solo coincide el dominio, el evento queda pendiente de revisión, sin verificar y con la etiqueta `unknown_sender`. El monitor omite el cuerpo del mensaje aunque el dominio haya superado la autenticación. No se buscan coincidencias por sufijo ni por subdominio. Los correos publicitarios también pueden quedar pendientes de revisión.

Si un mensaje parece ser de un banco, pero se desconoce su procedencia o falla la verificación, queda pendiente de revisión y no se entregan datos extraídos. El tamaño máximo del mensaje es de 1 MiB y la descarga inicial de encabezados se limita a 64 KiB. El monitor no muestra los archivos adjuntos ni sigue enlaces. `schema --watch` describe los eventos almacenados, por separado del contrato de `schema` para el análisis sin conexión. Los ID del monitor se basan en la identidad del mensaje de Gmail y la posición de la fila, no en el monto, la fecha ni la versión del analizador. Distintos mensajes pueden describir el mismo movimiento. El consumidor debe conciliarlos por separado.

La política del receptor exige que, tras un prefijo de entrega admitido, haya un encabezado `Received` que indique la entrada a Gmail y, junto a él, un encabezado `Authentication-Results: mx.google.com`. Entre ambos solo puede aparecer un `Received-SPF` opcional. Tanto DKIM para `header.i` como DMARC para `header.from` deben dar un resultado satisfactorio para el dominio exacto del remitente. Se admiten otras firmas DKIM válidas en cualquier orden, independientemente del proveedor de entrega. Si hay varias firmas, se exige que SPF también pase la verificación, que los dominios firmantes sean distintos y que los fragmentos de firma en Base64 tengan selectores y sean distintos entre sí, con distinción entre mayúsculas y minúsculas. La firma del proveedor por sí sola nunca basta.

La explicación de SPF que da Gmail debe coincidir con `smtp.mailfrom`, tanto si la dirección está entre comillas como si no lo está. Si está entre comillas, se exige la explicación completa que identifica al remitente permitido. Al comparar las partes locales de las direcciones, distingue entre mayúsculas y minúsculas. Al comparar los dominios y los elementos del protocolo, no hagas esa distinción. Hay una excepción para los casos en que Gmail convierte la dirección a minúsculas en la explicación: la dirección del sobre debe aparecer sin comillas y coincidir con la dirección From registrada sin distinguir entre mayúsculas y minúsculas, la parte local debe ser alfanumérica y la explicación completa debe usar la dirección registrada en minúsculas. Esta excepción nunca se aplica a direcciones de retorno con etiquetas. Si algún resultado adicional es negativo o tiene un formato incorrecto, el mensaje sigue quedando pendiente de revisión. Las rutas de reenvío no admitidas, los resultados contradictorios, los subdominios que no coincidan y los encabezados ambiguos también pueden hacer que se requiera una revisión.

Tanto los encabezados preliminares como los completos deben superar las verificaciones. Solo puede variar la división de los encabezados en líneas, salvo en `promerica.login.v1`: Gmail sustituye dos bytes de Latin-1 en el asunto preliminar por caracteres de reemplazo en UTF-8. Los bytes del asunto completo deben coincidir exactamente con los registrados. Todos los demás campos deben coincidir después de unir las líneas de cada encabezado y el único resultado debe ser un aviso de inicio de sesión ignorado. Esta excepción no puede autorizar una transacción. Los mensajes completos con discrepancias quedan sin verificar y pendientes de revisión para que el monitor pueda seguir procesando los avisos posteriores. Si la lectura se interrumpe durante la transmisión, el monitor vuelve a intentarlo. Estos criterios estrictos pueden dejar por fuera mensajes legítimos. El monitor no consulta el DNS ni verifica por sí mismo las firmas DKIM.

En SQLite, `checkpoint` guarda una huella del origen, UIDVALIDITY y el último UID revisado. `events(event_id, payload)` guarda un registro JSON normalizado por cada fila de cada mensaje. Una misma transacción actualiza el punto de control e inserta las filas. El monitor nunca sobrescribe un ID existente. Actualizar el analizador no hace que se vuelvan a procesar las filas anteriores. Si el servidor rechaza el inicio de sesión o el acceso al buzón, el proceso se detiene. Si la conexión se interrumpe, el monitor intenta restablecerla con tiempos de espera cada vez mayores, hasta un límite. Si el servidor sigue enviando una respuesta con formato incorrecto, la revisión puede quedar bloqueada. Investiga las reconexiones repetidas en lugar de omitir datos.

Si quedan archivos auxiliares de SQLite sin su base de datos, el punto de control está incompleto o cambia el origen o el valor de UIDVALIDITY, detén el proceso y conserva el estado original. Verifica la cuenta y el buzón, compara los resultados de una simulación de alcance limitado con registros de confianza y concilia manualmente los elementos faltantes. Solo entonces establece de forma deliberada un nuevo punto de partida en otro directorio. Nunca elimines el estado como medida de recuperación automática. Los eventos pendientes no vencen en el monitor. Usa `run` o un [publicador](delivery.es.md) independiente para vaciar la cola. Por defecto, ambos eliminan el contenido de los eventos a medida que se confirma su entrega.
