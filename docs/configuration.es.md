# Referencia de configuración

[English](configuration.md) · **Español**

En [Compose](docker.es.md) eliges los servicios, la imagen y los montajes. La aplicación no usa variables de entorno para leer la configuración de la cuenta. Las rutas que indiques en TOML y en los argumentos de la línea de comandos corresponden a ubicaciones **dentro** del contenedor. Guarda los archivos de despliegue fuera de la copia local del repositorio. Empieza con [config.example.toml](../config.example.toml). Las claves TOML desconocidas generan un error.

Consulta la [guía de la CLI](cli.es.md) para ver los comandos, los ejemplos y cómo definir un alias en el equipo anfitrión.

<a name="offline-cli"></a>

## CLI sin conexión

- `banks`: muestra los bancos y las plantillas que incluye Bancartero.
- `schema`: muestra el esquema JSON para el uso sin conexión; `schema --watch` muestra el esquema de los eventos que se entregan.
- `parse`: lee un correo en formato RFC de la entrada estándar (stdin) y escribe cero o más líneas JSON sin verificar en la salida estándar (stdout). Nunca uses esa salida para registrar transacciones automáticamente. Desactiva los registros del contenedor si manejas datos sensibles por stdin o stdout.

<a name="combined-run---config-configtoml"></a>

## Servicio combinado: `run --config /config.toml`

Elige `--out /out` (servicio `run` de Compose) o `--webhook /webhook.toml` (`run-webhook`). Ambos servicios usan el comando `run`, inicializan la base de datos configurada la primera vez que se ejecutan y admiten `--keep-payloads`. Monta los archivos de entrada de Gmail, el directorio de estado y un solo destino. Para usar `--once`, hacer simulaciones o consultar `--status`, usa los comandos independientes que se describen a continuación.

<a name="gmail-watch---config-configtoml"></a>

## Gmail: `watch --config /config.toml`

- `username` (obligatorio): dirección de correo con la que inicias sesión en Gmail.
- `password_file` (obligatorio): ruta absoluta al archivo con la contraseña de aplicación, por ejemplo, `/run/secrets/gmail`. Debe contener una sola cadena de caracteres ASCII imprimibles, sin espacios y con un salto de línea LF opcional al final. No incluyas la contraseña en el archivo TOML.
- `database` (obligatorio): ruta absoluta a la base de datos SQLite. En Compose es `/state/events.sqlite`. Usa una base de datos por buzón.
- `mailbox`: el valor predeterminado es `[Gmail]/All Mail`. Usa el nombre exacto del buzón en el servidor, no una búsqueda de mensajes sin leer.
- `interval`: número entero de segundos (5–1500). El valor predeterminado es 1500. IMAP IDLE activa el monitor de inmediato. Este intervalo controla la renovación de IDLE y las consultas periódicas de respaldo, no los reintentos de los webhooks.

El punto de conexión TLS de Gmail y la política de autenticación son fijos. De forma predeterminada, la primera ejecución comienza en el **final actual** del buzón. Las siguientes se reanudan desde el punto de control guardado. `--once` realiza un solo recorrido y guarda el punto de control. En cambio, `--dry-run --uids FIRST:LAST` muestra los totales de un intervalo de hasta 500 UID, incluidos ambos extremos, sin usar la base de datos ni entregar eventos. Aun así, lee correos reales. Consulta la [guía de confianza y recuperación](watch.es.md).

<a name="publisher-deliver---database-stateeventssqlite"></a>

## Publicador: `deliver --database /state/events.sqlite`

El publicador independiente necesita un punto de control creado por el monitor. Si usas contenedores separados, [inicializa la base de datos antes de iniciar ambos contenedores](docker.es.md#optional-two-container-setup).

Elige una sola opción: `--out /out` para entregar archivos o `--webhook /webhook.toml` para configurar la [URL, el archivo con la clave secreta HMAC, el tiempo de espera y los filtros por estado](webhooks.es.md). El monitor independiente nunca lee la configuración de los webhooks. Agrega `--status` para consultar cuántos eventos están pendientes o `--follow` para mantener el publicador en ejecución. Omite ambas opciones para procesar un solo lote. Si quieres conservar en SQLite el contenido de los eventos cuya entrega se dé por finalizada a partir de ese momento, agrega `--keep-payloads`. Consulta la [guía de retención y reintentos](delivery.es.md). Para cambiar las opciones en Compose, sustituye la lista completa de `command` del servicio elegido.

<a name="host-settings"></a>

## Configuración del equipo anfitrión

`BANCARTERO_IMAGE` selecciona la imagen. El valor predeterminado es `ghcr.io/leonardomor/bancartero:0.3.0`. Descarga la imagen de forma explícita y fija su digest en producción. `BANCARTERO_COMPOSE` es opcional y solo se usa en el [script del equipo anfitrión](docker.es.md#optional-host-command). Ninguna de las dos variables contiene secretos. Los archivos de secretos deben ser archivos regulares con permisos 0400 o 0600 y pertenecer al UID que ejecuta la aplicación. Tanto el directorio privado de estado como el de salida deben tener permisos 0700.
