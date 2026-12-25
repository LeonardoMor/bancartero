# Guía de la CLI de Bancartero

[English](cli.md) · **Español**

Bancartero se ejecuta en Docker. No necesitas Python ni una cuenta de Gmail para probarlo.
Desde la raíz del repositorio, [descarga la imagen o crea una local](docker.es.md) y ejecuta:

```sh
docker compose run --rm -T offline --help
docker compose run --rm -T offline parse < tests/fixtures/bac/purchase.mime
```

El segundo comando muestra la [compra del README](../README.es.md#qué-devuelve-bancartero).
El intérprete de comandos abre el archivo en tu equipo. Docker solo recibe el contenido.

## Usar `bancartero` en tu equipo

Elige una de estas formas de usar el [script de Docker](../scripts/bancartero).
Ninguna instala un servicio, descarga una imagen ni concede acceso a Docker.

**Agrega el comando al PATH** desde la raíz del repositorio. Así también podrás usarlo en scripts:

```sh
mkdir -p "$HOME/.local/bin"
install -m 0755 scripts/bancartero "$HOME/.local/bin/bancartero"
export PATH="$HOME/.local/bin:$PATH"
```

**O crea un alias** en Bash o Zsh. Ajusta la ruta al repositorio:

```sh
alias bancartero='"$HOME/Projects/bancartero/scripts/bancartero"'
```

Guarda la línea `export PATH` (si la necesitas) o el alias en `~/.bashrc` o `~/.zshrc`.
Abre una terminal nueva y comprueba `command -v bancartero` y `bancartero --help`.
Para usar la imagen local, exporta `BANCARTERO_IMAGE=bancartero:test` después de crearla.
La ayuda proviene de la imagen seleccionada, no del script.

## Comandos sin conexión

```sh
bancartero banks                      # Bancos e identificadores de plantillas
bancartero parse < notice.eml          # Un correo original de hasta 1 MiB
bancartero schema                     # Esquema JSON de la salida de parse
bancartero schema --watch             # Esquema JSON de los eventos entregados
```

`parse` imprime una línea JSON por evento. Un correo ajeno a los bancos puede no generar ninguna.
Protege la salida. Los eventos sin conexión son `unverified`, incluso si `status` es `parsed`.
El código de salida `0` indica que se procesó el mensaje; `1`, un fallo y `2`, argumentos incorrectos.

Usa `schema --watch` para archivos y webhooks. Este esquema rechaza los eventos
`unverified` salvo que su estado sea `needs_review`.

## Gmail y entrega de eventos

Primero [configura Compose](docker.es.md#optional-services). El script usa `./compose.yaml` por defecto.
Para ejecutar los comandos desde cualquier directorio, indica la ruta de **tu proyecto privado de confianza** en el equipo anfitrión:

```sh
export BANCARTERO_COMPOSE="$HOME/.config/bancartero/compose.yaml"
```

Las rutas de los siguientes comandos son **internas al contenedor**. Para ver la ayuda
sin montar credenciales, ejecuta `docker compose run --rm -T offline run --help` desde
el repositorio. Puedes sustituir el `run` que sigue a `offline` por cualquier comando.

**Servicio continuo:** elige uno de estos comandos en primer plano, no ambos.
No inicies otro monitor ni otro publicador si el servicio ya se está ejecutando.
Con una base de datos nueva se omiten los correos existentes. Al reiniciar se retoma la última posición guardada.

```sh
bancartero run --config /config.toml --out /out
# O envía webhooks firmados en lugar de escribir archivos:
bancartero run --config /config.toml --webhook /webhook.toml
```

**Procesos separados:** úsalos en lugar de `run` si necesitas controlar cada paso.

- `watch --config /config.toml` pone eventos en cola sin entregarlos. Agrega `--once` para un solo escaneo, incluida la [inicialización](docker.es.md#optional-two-container-setup). Como alternativa, `--dry-run --uids 1:50` lee correos reales pero solo informa cantidades, sin guardar el estado. El intervalo incluye ambos extremos y admite hasta 500 UID.
- `deliver --database /state/events.sqlite --out /out` publica hasta 100 eventos de la cola. Para enviar solicitudes POST firmadas, usa `--webhook /webhook.toml` en vez de `--out /out`. Agrega `--follow` para seguir publicando o `--status` para contar los pendientes sin enviarlos.
- `bancartero status` es un atajo **exclusivo del script** para consultar las entregas por archivo. Para webhooks, usa `bancartero deliver --database /state/events.sqlite --webhook /webhook.toml --status`.

Por defecto, `run` y `deliver` eliminan de SQLite el contenido de los eventos cuya entrega se confirmó.
Usa `--keep-payloads` para conservarlo. Consulta [cola y reintentos](delivery.es.md),
[webhooks](webhooks.es.md) y [configuración](configuration.es.md).
