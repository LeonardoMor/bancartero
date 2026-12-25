# Docker Compose y cómo volver a una versión anterior

[English](docker.md) · **Español**

Usa Linux, Docker Engine y Compose v2 o posterior. Bancartero no necesita que instales Python en el equipo anfitrión. Desde el directorio que contiene [compose.yaml](../compose.yaml), ejecuta:

```sh
docker pull ghcr.io/leonardomor/bancartero:0.2.1
docker compose --profile '*' config --quiet
docker compose run --rm -T offline banks
```

En producción, fija `BANCARTERO_IMAGE` al digest verificado del manifiesto con la referencia `ghcr.io/leonardomor/bancartero@sha256:…`. Si prefieres usar una imagen local que ya revisaste, ejecuta:

```sh
export BANCARTERO_IMAGE=bancartero:test
docker buildx build --check .
docker buildx build --load -t "$BANCARTERO_IMAGE" .
docker compose run --rm -T offline parse < tests/fixtures/bac/purchase.mime
```

La salida debe incluir `Example Market`, `12450.00` CRC y `unverified`. El servicio predeterminado muestra la lista de bancos y termina. No hay puertos de entrada abiertos. Compose elimina las capacidades de Linux, impide la elevación de privilegios, usa un sistema de archivos raíz de solo lectura y nunca descarga imágenes de forma implícita. La imagen usa el par UID:GID `65532:65532`. Si el consumidor local de archivos necesita otro UID que no sea el de root, cambia el valor de `user` en Compose para todos los servicios que usen los mismos archivos. No reemplaces la etiqueta de una imagen mientras haya una tarea en ejecución.

<a name="optional-services"></a>

## Servicios opcionales

Para mantener el monitoreo y la entrega en funcionamiento continuo, **ejecuta un solo contenedor**. Copia `compose.yaml` en un directorio privado fuera de la copia local del repositorio. En ese mismo directorio, prepara [config.toml](../config.example.toml), `gmail` y el directorio persistente `state/` según la [referencia de configuración](configuration.es.md). Los montajes fallan si faltan los archivos o directorios de origen. Ejecuta los siguientes comandos desde ese directorio privado. Al indicar el nombre de un servicio, activas su perfil. Nunca inicies todos los perfiles a la vez.

Primero autoriza el acceso al buzón y revisa el [contrato de entrega](delivery.es.md). En la primera ejecución, el servicio combinado crea la base de datos y guarda un punto de control al final del buzón tal como está en ese momento, antes de iniciar la entrega. Omite los correos que ya están en el buzón. No necesitas ejecutar un comando de inicialización aparte. Si la base de datos ya existe, el servicio se reanuda desde el punto de control y **puede entregar de inmediato todos los eventos pendientes**, incluso si el servicio IMAP no está disponible.

Elige **un solo** servicio por base de datos:

- **Archivos JSON:** Crea un directorio persistente `out/` y ejecuta `docker compose up -d run`. Da a los consumidores acceso únicamente a `out/`. Aunque reciban notificaciones del sistema de archivos, haz que vuelvan a revisar el directorio al iniciar y luego de forma periódica. Ejemplo: [Hermes](../examples/hermes/inbox.es.md).
- **Webhooks firmados:** Prepara `webhook.toml` y el archivo de clave `webhook` y ejecuta `docker compose up -d run-webhook`. Consulta la [guía de solicitudes POST firmadas](webhooks.es.md).

Comprueba el estado con `docker compose ps -a`. El contenedor ejecuta `run --config /config.toml` con un solo destino. Un hilo monitorea Gmail y otro entrega los eventos en cola. Cada uno usa su propia conexión a SQLite y hace sus reintentos de forma independiente. Un error fatal detiene el servicio. El ejemplo no incluye una política de reinicio automático.

Detén el servicio con `docker compose stop run` o `docker compose stop run-webhook`. Al recibir SIGINT o SIGTERM, es normal que el proceso termine con el código 130. Deja tiempo para que termine la entrega en curso y se cierre la sesión IMAP. Si el receptor es lento o los tiempos de espera del webhook son largos, aumenta el valor de `stop_grace_period` del ejemplo (75 segundos). El tiempo de espera del socket no limita la duración total de la solicitud. Si Docker fuerza la terminación del proceso antes de que este registre la confirmación de recepción, el receptor podría recibir el mismo evento otra vez.

**Si usas dos contenedores y quieres pasar a uno:** Detén el publicador y el monitor anteriores antes de iniciar el servicio combinado. Conserva el mismo buzón, el directorio `state/`, el destino y la configuración de retención. No necesitas convertir la base de datos ni volver a revisar los correos anteriores. Consulta la cola con `docker compose run --rm -T deliver deliver --database /state/events.sqlite --out /out --status` (para webhooks, usa `webhook deliver --database /state/events.sqlite --webhook /webhook.toml --status` después de `-T`). Nunca ejecutes dos monitores ni dos publicadores que compartan el mismo estado.

<a name="optional-two-container-setup"></a>

## Configuración opcional con dos contenedores

Usa esta configuración **en lugar del** servicio combinado para aislar las credenciales. Solo `watch` monta los archivos de entrada de Gmail. El publicador independiente monta el directorio de salida o las credenciales del webhook. Ambos contenedores comparten `state/`.

**Antes de iniciar los dos contenedores por primera vez**, prepara los mismos archivos que se indicaron arriba, detén cualquier monitor o publicador que esté en ejecución y ejecuta:

```sh
docker compose run --rm -T watch watch --config /config.toml --once
```

Espera a que el proceso termine con el código `0`. Si la base de datos es nueva, el contenedor temporal establece el punto de control. Si ya existe, revisa el buzón desde el punto de control guardado. No entrega eventos. Si falla, [revisa el estado](watch.es.md#safety-and-recovery) antes de continuar. Si inicias ambos contenedores con un directorio vacío, el publicador podría quedar detenido porque el punto de control aún no está listo.

Luego elige una de estas combinaciones:

- Archivos: `docker compose up -d watch deliver` (el publicador no tiene acceso a la red).
- Webhooks firmados: `docker compose up -d watch webhook`.

Verifica con `docker compose ps -a` que ambos servicios estén en ejecución. Los dos servicios de publicación usan `deliver --follow`. Para procesar un solo lote, consulta la [guía de entrega](delivery.es.md#run-one-batch).

<a name="optional-host-command"></a>

## Comando opcional en el equipo anfitrión

Descargar la imagen no instala ningún comando en el equipo anfitrión. Consulta la [guía de la CLI](cli.es.md) para instalar el comando solo para tu usuario o definir un alias. Para instalarlo en todo el sistema desde una copia de confianza del repositorio, usa `sudo install -m 0755 scripts/bancartero /usr/local/bin/bancartero`. Ejecuta el script con un usuario autorizado para usar Docker, no con `sudo`.

<a name="upgrade-and-recovery"></a>

## Actualización y recuperación

Detén el servicio combinado o, si usas servicios independientes, detén primero el publicador y luego el monitor. Pausa los consumidores y confirma que ningún proceso esté usando los volúmenes. Anota el ID exacto de la imagen, la versión de la configuración y el punto de control del consumidor. Antes de migrar, haz una copia de seguridad conjunta del directorio de estado **completo** (incluidos todos los archivos auxiliares de SQLite), la salida y el estado del consumidor. Conserva los permisos y los propietarios, cifra las copias de seguridad y comprueba que puedas restaurarlas en directorios privados separados. Mantén la imagen anterior disponible en el equipo local. No migres la única copia que tengas.

Para volver a la versión anterior, detén de nuevo todos los procesos que escriben datos. Guarda por separado el estado que quedó tras el fallo. Usa la imagen y la configuración compatibles de la versión anterior. Si cambió el esquema, restaura una copia de seguridad que corresponda a esa versión. Si la imagen proviene de un registro, descarga explícitamente la versión anterior con su digest verificado `ghcr.io/leonardomor/bancartero@sha256:…` y asigna esa referencia completa a `BANCARTERO_IMAGE`. Si creaste la imagen localmente, asigna una etiqueta local distinta al ID de imagen que guardaste y usa esa etiqueta como valor de la variable. Primero ejecuta la prueba sin conexión con el correo de ejemplo. Antes de reanudar el servicio, identifica y resuelve las discrepancias en los correos faltantes, las entregas de archivos y los efectos en los sistemas que reciben los eventos. Al restaurar un punto de control, es posible que se vuelvan a procesar notificaciones. Nunca reinicies el seguimiento de la continuidad solo para silenciar un error.

<a name="release-gate"></a>

## Requisitos para publicar una versión

La integración continua (CI) genera imágenes por separado para Linux AMD64 y ARM64 a partir de la misma copia del código, con emulación mediante QEMU en entornos de ejecución desechables. Comprueba la arquitectura de la imagen, el UID de ejecución, las restricciones de Compose, el registro de bancos, ambos esquemas, la salida de los casos de prueba y los archivos de licencia. Si se omite una arquitectura o falla su verificación, se bloquea la publicación. La CI solo tiene permisos de lectura. Crear una etiqueta no publica nada por sí solo. Solo para esta versión, una vez que la CI de master haya pasado todas las pruebas y tengas la aprobación, firma la etiqueta anotada `v0.2.1` en ese commit con una clave de firma SSH registrada del propietario. Luego ejecuta manualmente `release.yml` desde master con el SHA completo como valor de `revision`. Solo la tarea de publicación recibe permisos de escritura sobre los paquetes. Revisa las dos tareas de descarga en entornos limpios y verifica por separado el acceso anónimo. La visibilidad del paquete es independiente de la del código fuente.

Ejecuta las mismas comprobaciones desde la copia local del repositorio con una imagen creada localmente (usa `arm64` en ARM):

```sh
PYTHONPATH=src uv run --locked --no-dev python tests/smoke_image.py bancartero:test amd64
```

La prueba lee la salida de `docker image save` sin extraer archivos en el equipo anfitrión. Después de las cuatro capas de la imagen base de Python fijada, compara cada capa de la aplicación con la copia local del repositorio. Solo admite el directorio de trabajo, los avisos legales, el esquema y los archivos de Python bajo control de versiones que se usan en tiempo de ejecución. Los archivos adicionales (incluidas las herramientas de simulación y las pruebas), los enlaces y las eliminaciones hacen que la prueba falle, aunque una capa posterior los oculte. Si cambias la imagen base o el Dockerfile, revisa dónde terminan las capas de la base y empiezan las de la aplicación. Esta prueba no verifica la imagen base.

Con la red desactivada, la prueba sustituye el buzón por uno ficticio únicamente en `watch.connect`. Prueba los procesos independientes y el servicio combinado, incluidas las señales SIGINT y SIGTERM, la recuperación desde el punto de control y la persistencia de un único archivo tras el reinicio. Estos montajes temporales de directorios locales (bind mounts) usan el UID/GID del entorno de ejecución local para mantener las comprobaciones de propiedad. Los comandos sin conexión usan los valores predeterminados de la imagen. No se necesitan credenciales ni acceso a Gmail.

Antes de publicar cualquier versión, revisa los [límites de cobertura](formats.es.md), el historial del código fuente, las capas de la imagen y los avisos legales. Obtén la aprobación explícita del propietario para la etiqueta exacta de la versión y el destino. Decide por separado la visibilidad del repositorio y la del paquete. Solo después de obtener la aprobación, configura GHCR como destino mediante un cambio revisado en el proceso de publicación. Antes de dar la versión por publicada, verifica que el manifiesto publicado incluya ambas plataformas, comprueba el digest y la visibilidad del paquete y confirma que la imagen se pueda descargar en un entorno limpio en cada plataforma de destino.
