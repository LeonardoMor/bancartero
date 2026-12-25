# Entrega mediante webhooks firmados

[English](webhooks.md) · **Español**

Para cada base de datos del [monitor](watch.es.md), usa un solo receptor de confianza **en lugar de** la [entrega por archivos](delivery.es.md). Ambos métodos comparten el registro de entregas. La primera vez se puede enviar todo el historial pendiente, incluidos los datos financieros. Si cambias la URL, no se vuelven a enviar los eventos ya finalizados.

Monta un archivo `/webhook.toml` independiente y su clave de firma en modo de solo lectura, fuera del directorio de estado. Protege la configuración contra modificaciones: determina adónde se envían los eventos. Ninguno de los dos archivos puede apuntar a la base de datos ni a sus archivos auxiliares de SQLite.

```toml
url = "https://receiver.example.invalid/events"
secret_file = "/run/secrets/webhook"
timeout = 10
# statuses = ["parsed", "needs_review"]
```

- `url` y `secret_file` son obligatorios. Usa HTTPS con un certificado válido. Solo se admite HTTP sin cifrar si escribes la dirección IP de bucle local de forma literal, por ejemplo, `127.0.0.1` o `[::1]`, no `localhost`. No se admiten credenciales ni fragmentos en la URL, redirecciones ni proxies configurados mediante variables de entorno.
- Usa la ruta absoluta de un archivo regular que no sea un enlace simbólico, pertenezca al usuario que ejecuta el proceso y tenga permisos `0400` o `0600`. Comparte con el receptor una clave aleatoria de uso exclusivo, nunca la contraseña del buzón. Usa entre 32 y 4095 caracteres ASCII imprimibles sin espacios. Puedes agregar un único salto de línea (LF) al final. Ese LF **no** forma parte de la clave.
- `timeout` indica el tiempo de espera del socket en segundos. Debe ser un entero positivo (valor predeterminado: `10`). Por defecto, `statuses` incluye los tres estados: `parsed`, `needs_review`, `ignored`. Si lo especificas, usa un arreglo no vacío con nombres de esa lista. Se rechazan las claves de configuración desconocidas.

Para usar un solo contenedor, inícialo con `docker compose up -d run-webhook`. Este ejecuta `run --config /config.toml --webhook /webhook.toml`. Si usas [contenedores separados](docker.es.md#optional-two-container-setup), inicializa el punto de control antes de iniciar el publicador. Para ejecutar solo el publicador, necesitas acceso de escritura al volumen de estado existente y acceso por red al receptor.

Ejecuta este comando desde el directorio privado donde configuraste Compose en lugar de usar el servicio combinado `run-webhook`, nunca junto con otro publicador:

```sh
docker compose run --rm -T webhook deliver --database /state/events.sqlite --webhook /webhook.toml --follow
```

**El filtrado es definitivo.** Los eventos excluidos se cuentan como `filtered` sin enviar ninguna solicitud. Al igual que los eventos cuya recepción se confirmó, salen de la cola de pendientes y, por defecto, se elimina su contenido. Ampliar el filtro más adelante no permite recuperarlos.

<a name="receiver-contract"></a>

## Contrato del receptor

1. Acepta una solicitud `POST` con `Content-Type: application/json` por evento. Para verificar `X-Hub-Signature-256`, usa una comparación en tiempo constante. El valor esperado es `sha256=` seguido del HMAC-SHA256 en hexadecimal con letras minúsculas, calculado sobre los **bytes exactos del cuerpo de la solicitud**, incluido el LF final. Antes de verificar la firma, no analices el cuerpo, no elimines espacios ni saltos de línea y no vuelvas a serializarlo.
2. Decodifica el objeto JSON en UTF-8, valídalo con `schema --watch` y exige que `Idempotency-Key` coincida con el `event_id` del cuerpo firmado. Trata los campos como datos no confiables. No guardes la clave, los eventos ni los cuerpos de las respuestas en los registros de actividad.
3. Guarda el evento y su ID único juntos en almacenamiento persistente y confirma la escritura **antes** de devolver cualquier código `2xx`. Envía una respuesta HTTP completa, de preferencia `204 No Content`. Termina cada encabezado con CRLF y limita el cuerpo de la respuesta a 64 KiB. El publicador descarta el cuerpo después de comprobar cómo está delimitado. La entrega se realiza al menos una vez: si se agota el tiempo de espera o el proceso se interrumpe, se puede volver a enviar un evento ya aceptado. Si recibes un duplicado idéntico, confirma la recepción sin repetir la acción. Si los datos de un ID existente no coinciden, detén el procesamiento e investiga.

Un fallo de transporte o cualquier respuesta que no sea `2xx`, incluidas las redirecciones, deja el evento pendiente. Con `--follow`, el publicador espera cada vez más entre reintentos. Un rechazo persistente bloquea los eventos posteriores. Vigila los fallos y la cantidad de eventos en cola. La confirmación indica que el receptor guardó el evento de forma persistente, no que la transacción se haya liquidado. Distintos avisos de una misma transacción pueden tener ID diferentes.
