# Cómo probar la recepción de notificaciones sin hacer compras

[English](replay.md) · **Español**

Ejecuta estos comandos desde la raíz del repositorio con el entorno de desarrollo y la herramienta de línea de comandos de OpenSSL. Usan notificaciones ficticias, no Gmail. La imagen no incluye la herramienta de prueba ni sus dependencias.

```sh
PYTHONPATH=src uv run --locked python tests/replay.py --count 499 --duplicate --disconnect 77
PYTHONPATH=src uv run --locked python tests/replay.py --count 5 --mode timed --interval 1 --burst 2
```

El modo rápido anuncia la llegada de todo el lote a la vez. En el modo temporizado, de forma predeterminada llega un mensaje por segundo. `--burst` define cuántos mensajes se anuncian en cada notificación IDLE. `--disconnect` interrumpe el primer intento de obtener el mensaje con el UID indicado en la simulación. `--duplicate` repite el primer mensaje con un UID nuevo y la misma identidad de Gmail. El total de mensajes, incluidos los duplicados, debe estar en el rango 1–500. Una sola notificación IDLE puede anunciar muchos mensajes y un solo aviso bancario puede generar varias filas.

La herramienta de prueba usa un certificado TLS temporal y una conexión IMAP autenticada por la interfaz local de bucle invertido (loopback). Ejecuta el monitor con una base de datos SQLite en memoria, comprueba el punto de control y vuelve a abrir la base de datos. Comprueba si se repiten las escrituras o las descargas del cuerpo de los mensajes, valida cada evento según el esquema del monitor y exige que exista la fila cero para cada identidad distinta. Muestra totales, no eventos. Los casos que requieren revisión no cuentan como análisis exitosos. No se ejecutan integraciones de entrega, presupuesto ni mensajería. Para ver cómo se prueban el sistema de archivos real y el reinicio de los contenedores, consulta las [pruebas de Docker](docker.es.md).

<a name="optional-private-acceptance-check"></a>

## Prueba privada de aceptación (opcional)

Haz esta prueba solo si cuentas con una autorización aparte del titular del buzón. Ejecútala fuera de la integración continua (CI), en un equipo de confianza con los volcados de memoria desactivados y el espacio de intercambio desactivado o cifrado. Sustituye `--count` por `--gmail-config /absolute/path/to/config.toml --sender ADDRESS`. Usa una [configuración privada del monitor](watch.es.md). La prueba no abre la base de datos configurada. Repite `--sender` para cada dirección registrada. `--per-sender` limita la cantidad de resultados más recientes que se toman de la búsqueda por dirección (5 de forma predeterminada, 100 como máximo). Antes de leer la configuración, la herramienta comprueba que el total previsto, incluido el duplicado de `--duplicate`, no supere los 500 mensajes y que `--disconnect` esté entre 1 y ese total. Después de la captura, vuelve a comprobar la cantidad real.

Las búsquedas IMAP FROM admiten coincidencias parciales. Para cada UID de la muestra, el campo From debe contener una sola dirección que coincida exactamente con la de la consulta correspondiente. De lo contrario, la captura falla en vez de descartar el resultado sin avisar o buscar mensajes más antiguos. Solo se usan en la simulación los encabezados reconocidos. Solo se descarga el cuerpo de los mensajes autenticados que cumplen el límite de tamaño. La herramienta comprueba las marcas IMAP antes y después de la captura, limita los datos seleccionados a 64 MiB y se desconecta antes de reproducir los mensajes localmente. Si cambia el conjunto de marcas, la prueba falla. El orden de las marcas no importa.

Mantén los correos únicamente en la memoria del proceso. Nunca actives las trazas del protocolo, guardes muestras, compartas resultados privados ni uses mensajes reales como datos de prueba. Es posible que los correos antiguos no incluyan las pruebas de autenticación que se exigen hoy. La simulación no permite confirmar la liquidación de una transacción, comprobar la latencia de las notificaciones push de Gmail ni demostrar cómo se comportan los consumidores que reciben los eventos.
