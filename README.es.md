# Bancartero

[English](README.md) · **Español**

Convierte los correos de los bancos de Costa Rica en eventos de transacciones sin compartir el acceso a tu correo ni a tu banca en línea con otras herramientas de automatización.

Bancartero se ejecuta en Docker. Entrega archivos JSON o envía webhooks firmados. No registra transacciones en tu presupuesto ni necesita un modelo de IA.

## Qué llega a Gmail

![Notificación de BAC por una compra de CRC 12,450.00 en Example Market](docs/gmail.png)

*Vista de Gmail recreada a partir de un [correo ficticio](tests/fixtures/bac/purchase.mime).*

## Qué devuelve Bancartero

```json
{
  "amount": "12450.00",
  "amount_raw": "12,450.00",
  "bank": "BAC",
  "currency": "CRC",
  "direction": "debit",
  "event_id": "a4606fb0aff139f7fe880a4ac7a989b52682dd36aad38928602b2c5d31d970fa",
  "instrument_last4": "0000",
  "kind": "card_purchase",
  "merchant": "Example Market",
  "occurred_at": "2026-10-14T17:22:00-06:00",
  "reference": "00012345",
  "schema_version": 1,
  "status": "parsed",
  "template": "bac.card.v1",
  "trust": "unverified"
}
```

[Prueba el ejemplo](#prueba-con-un-correo-ficticio) con Docker. Esta es la salida completa de `parse`, con sangría para facilitar la lectura. Sin conexión no se puede autenticar al remitente, por lo que `trust` vale `unverified`.

## Ejemplos

- [Agregar un banco](examples/demo/README.es.md) con dos formatos de notificación.
- [Hermes](examples/hermes/README.es.md): clasificar una compra y enviar una notificación.
- [Webhook](examples/webhook/README.es.md): verificar la firma de un POST antes de leer el JSON.
- [YNAB](examples/ynab/README.es.md): preparar una transacción sin enviarla.

El [evento de ejemplo](examples/purchase.json) simula lo que entrega el monitor de Gmail tras verificar al remitente. Su ID se deriva del mensaje en el buzón. Ejecuta los ejemplos con [uv](#desarrollo) desde la raíz del repositorio.

## Ejecutar con Docker

**Un solo contenedor puede leer Gmail y entregar los eventos.** Después de [configurarlo](docs/docker.es.md#optional-services), elige un destino:

- Archivos JSON: `docker compose up -d run`
- [Webhooks firmados](docs/webhooks.es.md): `docker compose up -d run-webhook`

Un proceso ejecuta dos hilos. El [monitor](docs/watch.es.md) guarda juntos en SQLite los eventos y la última posición del buzón. El [publicador](docs/delivery.es.md) reintenta las entregas de forma independiente y, por defecto, borra el contenido de los eventos confirmados. La primera vez, el servicio inicializa la base de datos y empieza a partir del último correo existente. No hace falta un escaneo previo.

**Si actualizas desde 0.1.x:** detén los dos contenedores anteriores antes de iniciar el servicio combinado. Conserva el directorio de estado y el destino. El servicio combinado tiene acceso tanto a Gmail como al destino. Si necesitas [aislar las credenciales](docs/docker.es.md#optional-two-container-setup), puedes usar los servicios por separado con una base de datos ya inicializada. `watch` por sí solo no entrega eventos.

**Sin conexión basta con un contenedor temporal.** `parse` lee un correo de la entrada estándar sin conectarse a Gmail ni autenticar al remitente. Para listar los bancos compatibles sin iniciar el monitor ni el publicador:

```sh
docker pull ghcr.io/leonardomor/bancartero:0.2.1
docker compose run --rm -T offline banks
```

Consulta el [archivo de Compose](compose.yaml) y la [guía de instalación](docs/docker.es.md). No se exponen puertos. El acceso al correo y la entrega son opcionales. También puedes consultar la [guía de la CLI y su uso en el equipo anfitrión](docs/cli.es.md), la [referencia de configuración](docs/configuration.es.md), el [ejemplo de Hermes](examples/hermes/README.es.md) y su [skill](skills/bancartero/SKILL.md).

## Prueba con un correo ficticio

Desde la raíz del repositorio, crea una imagen local y ejecútala sin red y con el sistema de archivos en modo de solo lectura:

```sh
docker buildx build --load -t bancartero:test .
docker run --rm -i --network none --read-only bancartero:test parse < tests/fixtures/bac/purchase.mime
```

El resultado es un evento `parsed` de `Example Market` por `12450.00` CRC. Cada línea es un [evento JSON v1](schema/event-v1.json). Los mismos bytes de entrada y la misma posición de fila generan el mismo ID. Dos correos sobre una misma compra pueden tener IDs distintos. No los uses como prueba de que hubo dos transacciones.

Los [detalles de una transferencia](docs/formats.es.md#transfer-details) pueden incluir nombres, terminaciones de cuentas y conceptos de texto libre. Trátalos como datos sensibles y no confiables. Si actualizas desde una versión anterior a la 0.1.1 y tu receptor valida el esquema estrictamente, actualízalo con `schema --watch` antes de enviar eventos.

- `parsed`: se extrajeron los datos de la transacción. **No confirma que el banco la haya liquidado.** Para cálculos usa `amount` (decimal positivo en caracteres ASCII, con punto, dos decimales y sin separador de miles). `amount_raw` conserva el [formato numérico original](docs/formats.es.md#monetary-fields). Los eventos sin conexión llevan `trust: unverified`; no los uses para registrar movimientos automáticamente.
- `needs_review`: formato desconocido, datos contradictorios o información incompleta. Para eventos del monitor, [localiza el correo original en Gmail](docs/watch.es.md#matching-a-gmail-message-to-a-watcher-event) por el ID completo del evento, no por el asunto ni por la hora. La dirección de una transferencia se refiere a la cuenta indicada, no al titular del buzón.
- `ignored`: se identificó un resultado que no corresponde a una compra, como un rechazo.

El código de salida `0` indica que se procesó el mensaje, incluso si requiere revisión. Una dirección desconocida en un dominio bancario registrado genera una revisión `unknown_sender` sin verificar, nunca una transacción. Los dominios ajenos no generan eventos. `1` indica un mensaje inválido o no compatible y `2`, argumentos incorrectos. Límite: 1 MiB. Protege la salida estándar: puede contener datos financieros.

## Bancos compatibles

Bancartero (*banco* + *cartero*) reconoce [ciertas notificaciones](docs/formats.es.md) de BAC Credomatic, Banco Nacional, Banco de Costa Rica, Banco Popular, Davivienda, MultiMoney, Promerica y Wink.

Ejecuta `docker run --rm --network none --read-only bancartero:test banks` para listar las plantillas de tu imagen. La [guía de contribución](CONTRIBUTING.es.md) incluye un ejemplo con dos plantillas. Para agregar un banco se añade un paquete y se reconstruye la imagen. No se instala código procedente del correo ni de un servidor de complementos.

## Desarrollo

Usa Python 3.14, uv y la CLI de OpenSSL (para la prueba TLS local y temporal). En producción, Bancartero solo usa la biblioteca estándar de Python.

```sh
uv sync --locked --dev
uv run --locked pytest -q
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked mypy src tests examples
```

Consulta las [pruebas del monitor](docs/replay.es.md), los [formatos compatibles](docs/formats.es.md) y la [atribución de Movo bajo la licencia MIT](THIRD_PARTY_NOTICES).

**Privacidad:** nunca incluyas correos bancarios reales, capturas de pantalla reales, encabezados reales, datos de cuentas ni credenciales en incidencias, commits o archivos de prueba. Recrea el formato con datos ficticios.

[Licencia MIT](LICENSE)
