# Cómo agregar un banco o un formato de aviso

[English](CONTRIBUTING.md) · **Español**

Empieza con [el banco ficticio](examples/demo/README.es.md). Sus dos avisos provienen del mismo remitente y te muestran cómo distinguir los formatos sin modificar la CLI. El ejemplo está fuera del paquete que se usa en tiempo de ejecución y no se incluye en la imagen.

**Nunca envíes correos, capturas de pantalla, encabezados, identificadores ni credenciales reales**, ni siquiera en un reporte privado. Reconstruye el formato con datos ficticios. Usa `.invalid` para las direcciones ficticias. Si colaboras en nombre de un banco, comparte únicamente material que tengas permiso de publicar.

## ¿Qué va en cada parte?

- **Paquete del banco** (`src/bancartero/banks/<slug>/`): define el espacio de nombres. Su archivo `__init__.py` identifica el banco, las direcciones exactas de remitente que registra y las plantillas que admite. El remitente permite seleccionar las plantillas candidatas, pero no demuestra la autenticidad del correo.
- **Módulo de la plantilla** (por ejemplo, `card.py`): define cómo reconocer el formato, qué significa el aviso y por qué un mensaje concreto está incompleto, es contradictorio o no corresponde a una transacción. Si agregas un formato a un banco existente, coloca el módulo junto a los demás. No dupliques un analizador por un cambio meramente visual.
- **Núcleo**: se encarga de decodificar los mensajes, dirigirlos a las plantillas, conciliar las versiones en texto plano y HTML, generar los identificadores de evento y producir la salida. Nunca agregues aquí lógica específica de un banco. Si necesitas un tipo de evento realmente nuevo, primero hay que discutir el contrato de datos.

## Prueba el ejemplo y luego agrega tu propio formato

Desde la raíz del repositorio, ejecuta `uv sync --locked --dev` y luego:

```sh
uv run --locked pytest -q tests/test_registry.py
PYTHONPATH=src uv run --locked python -m bancartero banks
```

Las pruebas agregan `examples/` a la ruta de búsqueda de paquetes solo para los casos de demostración. Ambos mensajes usan el remitente `notify@demo.invalid` y el asunto `Purchase`. El primer analizador reconoce una oración con fecha, hora y diferencia horaria respecto a UTC. El segundo reconoce un comprobante con campos separados por barras verticales y una hora local. Consulta [los mensajes de entrada y los resultados esperados](tests/test_registry.py).

1. Copia `examples/demo/` a `src/bancartero/banks/<slug>/`. Elige un nombre de paquete de Python único y en minúsculas. Conserva solo los módulos que necesites. Si el banco ya existe, agrega un módulo e incluye su `TEMPLATE` en la tupla `BANK.templates` del banco en lugar de copiar el ejemplo.
2. Asigna a `Bank.name` un nombre único para mostrar y a `senders` las direcciones exactas en minúsculas que no haya registrado ningún otro banco. En ese mismo registro, agrega a `Bank.domains` los dominios propios del banco, escritos exactamente y en minúsculas (consulta `examples/demo`). El proceso de detección de paquetes genera ambos mapas automáticamente. Cada dominio de la lista debe tener un remitente registrado y pertenecer a un solo banco. Omite los proveedores compartidos, los comodines y los dominios superiores que no hayas confirmado. Prueba que una dirección nueva de un dominio de la lista produzca `unknown_sender` incluso si el cuerpo contiene un aviso de compra válido, y que se ignore un dominio parecido. Cada `Template.id` debe empezar con el nombre del directorio, por ejemplo, `example.purchase.v1`. Reserva `review` para el enrutador. Declara `kind`, `direction` y la estructura de salida (`shape`). Usa `subject` para exigir una coincidencia exacta o un predicado restrictivo si el asunto varía. Limita `senders` en las plantillas que solo usen algunas direcciones del banco y define `can_ignore=True` únicamente si el analizador reconoce de forma explícita los casos que se deben ignorar.
3. Implementa `parse(text)` para procesar un solo cuerpo de mensaje ya decodificado. Si no hay coincidencia, devuelve `[]`. Devuelve un diccionario por cada fila reconocida. Para `parsed`, proporciona los campos de la estructura elegida. Para `needs_review` o `ignored`, indica un motivo breve y legible por máquina en `reason` en lugar de incluir campos financieros. Si coinciden dos plantillas, el resultado es `ambiguous_template`; no se elige la primera. Las versiones MIME que discrepan nunca deben generar dos compras.
4. Si modificas los registros, vuelve a generar el contrato que se guarda en el repositorio. No edites a mano el JSON generado:

```sh
PYTHONPATH=src uv run --locked python -m bancartero schema > schema/event-v1.json
```

Importa `NUMBER` y `canonical` de `bancartero.money` en lugar de definir otras reglas para interpretar montos. Captura toda la expresión numérica en `amount_raw` y usa `canonical` para `amount` y para las comparaciones. Usa `compact` en lugar de reducir los espacios entre dígitos. Comprueba de forma explícita la moneda y los límites de cada campo. Define `grouping` solo si la plantilla sigue una convención de agrupación establecida. Prueba [ambos campos monetarios](docs/formats.es.md#monetary-fields), los grupos de dígitos mal formados y los datos contradictorios. Nunca incluyas montos en eventos que requieran revisión o se hayan ignorado.

Las estructuras de tarjeta requieren un monto positivo expresado como una cadena con dos decimales, la moneda y el comercio. Incluye `instrument_last4` solo si la estructura lo contempla. `offset_card` exige `occurred_at` con `-06:00` y admite CRC o USD. `local_card` exige una referencia de ocho dígitos y la hora local con precisión de minutos. `local_receipt` exige CRC, una referencia de diez dígitos y `local_time` con precisión de minutos, sin indicar la diferencia horaria respecto a UTC. Consulta [el generador del esquema](src/bancartero/schema.py). `local_card_seconds` usa segundos y una referencia de siete dígitos. `card_seconds_ref12` y `card_minutes_ref12` usan referencias de 12 dígitos y conservan la precisión horaria de cada formato.

`mobile_transfer` (segundos) y `mobile_minutes` (minutos) exigen una referencia de 25 dígitos y no incluyen la terminación de la cuenta. El código que los usa debe identificar la cuenta por otros medios. `account_minutes` exige la terminación y una referencia de 25 dígitos. Para débitos en CRC también admite `FT` seguido de cinco dígitos y cinco letras ASCII mayúsculas.

Tanto `local_transfer` como `offset_transfer` exigen `account_last4`, una referencia expresada como una cadena de dígitos, la moneda y el monto. `offset_transfer` exige `occurred_at` y permite incluir `counterparty_account_last4` si consta de forma explícita. `local_transfer` exige `local_time` con segundos y no admite la terminación de la cuenta de la contraparte. `named_credit` y `named_accounts` amplían `local_transfer` con [detalles de la transferencia](docs/formats.es.md#transfer-details). Usa `_source_holder` y `_destination_holder` para los titulares identificados expresamente, `_source_name` y `_destination_name` para las partes mencionadas por nombre y `_concept` para la descripción. Después de comparar las versiones MIME, el generador de eventos determina el papel de cada parte a partir de estos campos y las terminaciones indicadas. Usa `counterparty_account_last4` solo si la estructura lo permite. Si el aviso admite movimientos en ambos sentidos, usa `direction="from_row"` y exige que cada fila analizada indique expresamente si se trata de un crédito (`credit`) o un débito (`debit`). El sentido del movimiento se refiere a la cuenta indicada en el aviso, no a la persona titular del buzón.

`local_payment` agrega la terminación del instrumento de destino (`instrument_last4`) a la estructura de `local_transfer`. `local_service` exige la terminación de la cuenta de origen, una referencia de autorización de nueve dígitos, CRC y la hora local con milisegundos. `local_cash` incluye la hora local con precisión de segundos, sin cuenta ni referencia. La estructura `notice` no permite devolver transacciones analizadas, aunque la alerta incluya un monto. Nunca inventes una clave de enrutamiento.

## Haz pruebas antes de abrir un PR

1. Crea un caso ficticio que deba procesarse correctamente y comprueba la salida exacta, incluidos la moneda, el sentido del movimiento, la precisión de la fecha y la referencia. Incluye un caso parecido de otra plantilla y un remitente ajeno al banco.
2. Prueba los casos en que falten campos, haya montos contradictorios, se haya rechazado o reversado la transacción o las versiones en texto plano y HTML discrepen. Si los datos no son concluyentes, no se debe generar una compra. No supongas la zona horaria, no uses la fecha de entrega del correo en lugar de la fecha de la transacción, no conviertas monedas ni redondees números de punto flotante.
3. Ejecuta las [verificaciones de desarrollo](README.es.md#desarrollo) y vuelve a compilar la imagen. Comprueba la salida de `banks` y procesa un mensaje ficticio con `parse` sin acceso a la red.
4. Documenta la cobertura y las limitaciones en [formats.es.md](docs/formats.es.md). Inicia el módulo con un comentario breve sobre su procedencia. Si adaptas código, indica la revisión exacta de la fuente y conserva los avisos de licencia obligatorios.

Los módulos son código Python revisado que se incluye al compilar la imagen. Asegúrate de que funcionen de forma determinista y sin conexión: no hagas llamadas de red, no escribas archivos, no accedas a buzones, no ejecutes adjuntos, no guardes el cuerpo de los mensajes en registros ni descargues el contenido de los enlaces. No instales complementos en tiempo de ejecución.
