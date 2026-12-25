# Revisar una bandeja de Bancartero con Hermes

[English](inbox.md) · **Español**

Empieza con [dry_run.py](dry_run.py). Cuenta archivos según el estado del evento sin borrarlos ni llamar a modelos o API financieras. Si repites la revisión, volverá a contar los mismos archivos. La [skill opcional](../../skills/bancartero/SKILL.md) sirve de guía para el operador; **no** es el programa que se ejecuta periódicamente.

## Entrega por archivos

En el equipo que genera los eventos, [configura Compose](../../docs/docker.es.md). Desde el directorio privado de Compose, exporta el esquema con la **misma imagen** que generó los eventos. No uses el esquema de `parse` sin conexión.

```sh
umask 077
docker compose run --rm -T offline schema --watch > watch.json
```

Después de autorizar el acceso al correo y revisar los pendientes, `docker compose up -d run` inicia el monitor y el publicador de archivos en un contenedor. Los eventos pendientes pueden entregarse de inmediato.

Dale al lector únicamente `watch.json` y acceso de solo lectura a `out/`. **No** le des acceso al directorio superior, al socket de Docker, a las credenciales de correo ni a la base de datos SQLite. Usa el mismo UID asignado, un directorio privado de confianza (0700) y archivos de eventos regulares (0600). Aísla el proceso mediante montajes o un entorno aislado; un perfil de Hermes por sí solo no ofrece ese aislamiento.

## Ejecutar una vez y luego programar

En el equipo lector, usa un directorio privado como `/srv/bancartero-reader`, con `watch.json` y `out/` como se indicó antes. Empieza con una bandeja aparte, vacía o con datos ficticios. Desde el repositorio en ese equipo, con Python 3.14:

```sh
umask 077
reader=/srv/bancartero-reader
cp examples/hermes/dry_run.py "$reader/"
python3.14 -m venv "$reader/venv"
"$reader/venv/bin/python" -m pip install 'jsonschema>=4,<5'
"$reader/venv/bin/python" -I "$reader/dry_run.py" "$reader/out" "$reader/watch.json"
```

Una bandeja vacía devuelve `{"parsed": 0, "needs_review": 0, "ignored": 0}`.
El programa omite los nombres que no corresponden a eventos, incluidos los archivos temporales. Si un archivo final no es seguro, un evento no es válido o un ID no coincide, la ejecución falla sin imprimir el contenido. Para probar una compra ficticia y varios casos de rechazo, ejecuta `uv run --locked pytest -q tests/test_hermes_skill.py` en el repositorio de desarrollo.

Para un perfil de Hermes existente (por ejemplo, `v`), guarda este **archivo** en `~/.hermes/profiles/v/scripts/bancartero.sh`. Ajusta la ruta si el perfil usa otro directorio base. Usa un directorio privado para los scripts y permisos 0700 para el archivo. Ajusta la ruta absoluta del lector en ambos sitios: cron no admite argumentos en `--script`.

```bash
#!/usr/bin/env bash
reader=/srv/bancartero-reader
exec "$reader/venv/bin/python" -I "$reader/dry_run.py" "$reader/out" "$reader/watch.json"
```

Con el programador del gateway del perfil activo, comprueba que la tarea no exista antes de crearla. Usa [cron en modo solo script](https://hermes-agent.nousresearch.com/docs/user-guide/features/cron) con entrega local para que el historial local solo reciba los totales:

```sh
hermes -p v cron status
hermes -p v cron list
hermes -p v cron create 'every 5m' --name bancartero-check --no-agent --script bancartero.sh --deliver local
hermes -p v cron list
```

Ejecuta `hermes -p v cron run JOB_ID` con el ID devuelto y compara el resultado local con el conteo manual sin modificar la bandeja entre ambos. Para pausar la tarea, usa `hermes -p v cron pause JOB_ID`. Vigila los fallos y el uso del disco: este ejemplo vuelve a leer toda la bandeja y **nunca confirma la entrega**. Si necesitas orientación interactiva, copia `skills/bancartero/SKILL.md` a `skills/bancartero/` en el perfil elegido y verifica el resultado con `hermes -p v skills list`. No envíes eventos, errores del validador ni credenciales al chat ni a los registros.

Antes de sustituir el ejemplo por un importador privado, sigue el [contrato del consumidor](../../docs/delivery.es.md) y las comprobaciones de la skill sobre cuentas, categorías, eventos repetidos y YNAB. Haz las pruebas con la escritura desactivada y pide autorización por separado.

## Alternativa: webhook autenticado

Usa [`run-webhook`](../../docs/webhooks.es.md) **en lugar de** `run`. Comparten el registro de entregas: ejecutar ambos no envía una copia a cada destino.

Usa un receptor HTTPS privado con un secreto compartido. Antes de interpretar el cuerpo, compara `X-Hub-Signature-256` en tiempo constante con `sha256=` seguido del HMAC-SHA256 en hexadecimal y minúsculas, calculado sobre el cuerpo exacto **incluido el salto de línea final**. Valida el evento del monitor y exige que `Idempotency-Key` coincida con `event_id`. Antes de responder con `2xx`, guarda el evento de forma persistente o confirma que es idéntico al ya recibido. Rechaza repeticiones con datos distintos.

Una respuesta `2xx` del gateway de Hermes por sí sola **no** garantiza que el evento se haya guardado o procesado. Después de guardarlo, envía solo una señal de activación sin datos y mantén una revisión periódica de recuperación. No incluyas el JSON financiero en las instrucciones de un agente.
