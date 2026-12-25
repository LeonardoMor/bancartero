# Formatos de avisos bancarios

[English](formats.md) · **Español**

Empieza cada analizador bancario con un comentario breve sobre su procedencia. Si adaptas código, enlaza el archivo original en la revisión exacta que usaste. Si desarrollas el analizador de forma independiente, indica que es trabajo original de Bancartero.

## Cobertura y monedas

Basa los formatos nuevos en un aviso bancario que hayas observado o en el analizador original enlazado. En las pruebas, usa solo valores y conjuntos de etiquetas reconstruidos. Las pruebas no demuestran que un banco envíe una variante en particular. Si no hay una muestra privada, conserva las adaptaciones del código original, pero no amplíes por ese motivo las reglas que definen qué formatos aceptan.

Las listas indican qué datos puede devolver el analizador cuando reconoce una transacción. No confirman la liquidación de la transacción ni la titularidad de la cuenta. Los avisos que solo se envían a revisión y los que se ignoran no generan monto ni moneda.

- Solo CRC: pagos de servicios en el BAC, transferencias recibidas en el BN, compras con tarjeta en Promerica y MultiMoney, y débitos móviles en el Banco Popular.
- CRC o USD: compras con tarjeta, SINPE, transferencias locales, pagos y retiros en el BAC; comprobantes de compra del BN; movimientos de cuenta, autorizaciones y compras con tarjeta en Davivienda; transferencias en MultiMoney; compras con tarjeta en el BCR; compras con tarjeta, movimientos de cuenta y SINPE recibidos en el Banco Popular; SINPE recibidos en Wink.
- Sin datos financieros de salida: códigos de retiro del BAC; DTR del BN; transferencias entre dos cuentas en Davivienda; SINPE del BCR; SINPE enviados, pagos y compras con tarjeta en Wink; y los avisos y comprobantes que se detallan más adelante.

<a name="monetary-fields"></a>

## Campos monetarios

Los eventos nuevos que se procesan correctamente incluyen ambas cadenas. Por ejemplo, `CRC 1 234,5` da como resultado `"currency": "CRC", "amount": "1234.50", "amount_raw": "1 234,5"`.

- `amount` es positivo y solo contiene dígitos ASCII, salvo por el punto decimal, que va seguido de exactamente dos dígitos. No lleva separadores de miles, signo, exponente ni ceros innecesarios a la izquierda. A los enteros se les agrega `.00`; si hay un solo decimal, se agrega un cero al final. No uses números de punto flotante binario, redondeos ni conversiones de moneda. Usa `direction` para indicar el sentido del movimiento.
- `amount_raw` contiene la expresión numérica decodificada, sin la moneda ni las etiquetas que la rodean. Conserva los signos de puntuación, los espacios y la cantidad de decimales. Si las versiones MIME coinciden, conserva la escritura de la primera. Si los valores discrepan, se requiere revisión. En los formatos que comparan todo el comprobante en privado, incluso una diferencia de presentación puede hacer que el aviso quede en revisión. Es posible que los eventos v1 anteriores no incluyan este campo. Si tu aplicación consumidora incluye un esquema cerrado, actualízalo antes de leer eventos nuevos.
- Los dígitos pueden venir sin agrupar o en grupos regulares de tres separados por comas, puntos, espacios simples, espacios de no separación (U+00A0) o espacios estrechos de no separación (U+202F). La parte decimal se introduce con una coma o un punto distinto del separador de grupos, seguido de uno o dos dígitos. `1,234.56`, `1.234,56` y `1 234,56` representan el mismo monto: `1234.56`. Si hay un solo signo de puntuación seguido de tres dígitos, acéptalo como separador de miles únicamente si la plantilla establece esa convención. De lo contrario, envía el aviso a revisión. No registres como compras los casos con grupos mal formados, precisión no admitida, monto cero o datos contradictorios.

## BAC Credomatic — compras con tarjeta (versión preliminar sin conexión)

El analizador inicial está diseñado para el formato en español `Notificación de Transacción`. Si el encabezado indica uno de los remitentes configurados para el BAC, se selecciona la plantilla, pero **no** se autentica al remitente. Nunca uses la salida del análisis sin conexión para ejecutar acciones financieras sin supervisión.

La cobertura se basa en mensajes MIME ficticios, no en una auditoría del buzón de un cliente. `bac.card.v1` adapta [el analizador de Movo](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacCard.js). Estas son las diferencias principales:

- Exige que la moneda se indique expresamente y usa montos positivos exactos. No des por hecho que la moneda es CRC ni redondees números de punto flotante. Se admiten compras en CRC y USD sin aplicar conversiones por tipo de cambio.
- Usa la hora de la compra en Costa Rica, no la hora de recepción del correo. Si falta la hora, no uses el mediodía en su lugar. Mantén la terminación de la tarjeta separada del texto del comercio.
- Acepta las etiquetas AMEX, VISA, MASTER o MASTERCARD con el número de tarjeta enmascarado, con o sin dos puntos. Después del monto final, elimina únicamente el pie de página de soporte y avisos legales si está completo y se reconoce. Si la referencia está vacía en ese formato, se omite. Los pies de página antiguos de suscripciones o preferencias y los textos finales desconocidos requieren revisión.
- Excluye las transacciones rechazadas de los gastos. Un reembolso, un reverso, un formato ambiguo o un tipo de transacción no admitido no se considera una compra ordinaria.
- Devuelve cada fila, no solo la primera compra. Compara las versiones MIME decodificadas en vez de registrar ambas. Si las interpretaciones discrepan, se requiere revisión.

<a name="transfer-details"></a>

## Detalles de las transferencias

Desde la versión 0.1.1, las transferencias que reconoce el analizador pueden incluir `source`, `destination` y `concept`. Estos campos son opcionales para que los eventos v1 anteriores sigan siendo válidos. `holder` corresponde a una persona identificada expresamente como `Titular`; `name` es el nombre de quien envía o recibe los fondos y no implica titularidad. Los saludos no son etiquetas de cuenta. El campo `account_last4` de cada parte es una cadena.

El campo `account_last4` del nivel superior sigue indicando la terminación de la cuenta de destino que recibió el crédito o de la cuenta de origen a la que se aplicó el débito. `counterparty_account_last4` indica la terminación de la otra cuenta, si consta en el aviso. Los números de teléfono no son números de cuenta. El analizador omite los detalles de texto libre que superen los 200 caracteres o contengan 13 dígitos o más. Trata todo el texto restante como datos sensibles y no confiables. No guardes el contenido de los eventos en los registros. Antes de actualizar el componente que publica los eventos, actualiza los consumidores que aplican una validación estricta con `schema --watch`. Los eventos existentes no se vuelven a calcular.

## BAC Credomatic — transferencias

`bac.sinpe.v1` reconoce ciertos avisos de crédito y débito por SINPE. Amplía [la plantilla SINPE de Movo](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacSinpe.js). Exige una mención explícita de débito o crédito, una referencia, una cuenta identificada, un monto positivo, la moneda y la fecha y hora del aviso original. Conserva la precisión original en hora de Costa Rica. La moneda la determina el campo del monto, no la descripción del pago. Si el aviso indica expresamente un rechazo reconocido por la plantilla, el resultado es `ignored`. No es un analizador genérico de SINPE Móvil.

`bac.local.v1` reconoce una transferencia electrónica local a una cuenta de destino enmascarada. El valor `credit` se refiere a **esa cuenta de destino**, no necesariamente a la persona que recibió una copia del correo. No se deduce cuál fue la cuenta debitada. No se presupone ninguna diferencia horaria respecto a UTC para la fecha y hora locales. Un correo del mismo remitente sobre la aplicación futura de un SINPE no es un crédito local y pasa a revisión.

Ambas plantillas devuelven `kind: transfer`. La de SINPE incluye las terminaciones y el concepto cuando aparecen en el aviso. Los créditos locales incluyen el nombre de quien envía los fondos, la terminación de la cuenta de destino y el concepto. No deduzcas que hubo un ingreso, un gasto o una transferencia entre cuentas propias a partir de los nombres, una terminación de cuatro dígitos o el hecho de haber recibido un correo. Los consumidores deben identificar las cuentas por otros medios y conciliar los avisos duplicados. En el texto libre, el analizador busca expresiones comunes que indiquen contradicciones u operaciones futuras, pero no cubre todas las formas de expresarlas. Que se haya procesado el aviso no demuestra que la transacción se haya liquidado. No se devuelven números IBAN completos. La referencia bancaria es un dato sensible. Las pruebas usan reconstrucciones ficticias. También se verificaron en privado algunos formatos con avisos autorizados.

## Promerica — compra con tarjeta en CRC e inicio de sesión móvil

`promerica.card.v1` es una implementación independiente que se verificó con un formato HTML autorizado. Las pruebas reconstruyen el formato con valores ficticios. El remitente que figura en el mensaje, `info@promerica.fi.cr`, solo sirve para dirigirlo a la plantilla. El formato admitido contiene un único monto en CRC, una tarjeta enmascarada, una autorización y una referencia numéricas, un comercio y una fecha en español con la hora precisa al minuto.

Deben coincidir el asunto exacto `Tu transacción fue procesada ¡Revisá tu comprobante!`, el encabezado que confirma el éxito de la operación, el texto que introduce el detalle y los campos del comprobante en el orden previsto. Es la plantilla la que determina que se trata de una compra que genera un débito (`parsed`, `card_purchase`, `debit`); el aviso no indica explícitamente el sentido del movimiento. El monto se mantiene positivo. `local_time` conserva la precisión de minutos sin presuponer una diferencia horaria respecto a UTC. Si un reembolso usa la misma plantilla sin texto que permita distinguirlo, podría clasificarse mal. Otros asuntos y formatos de compra requieren revisión. Si `Monto` indica una moneda no admitida, hay comprobantes duplicados o se detectan contradicciones, se omiten los campos del comprobante. La búsqueda de montos adicionales es heurística: los códigos desconocidos de tres letras junto a montos enteros se comprueban en líneas independientes, no en cualquier parte del texto. No registres la transacción automáticamente.

## BAC Credomatic — pagos y retiros sin tarjeta

- `bac.payment.v1`: un pago de tarjeta es un único débito de la cuenta que termina en `account_last4` a favor de la tarjeta que termina en `instrument_last4`, **no** otra compra. Exige que coincidan los montos y las monedas. No deduzcas quién es titular de la tarjeta ni crees un segundo asiento a partir del mismo comprobante.
- `bac.service.v1`: recargas y ciertos pagos de servicios en CRC con cargo a una cuenta. Usa el número de autorización como `reference`, conserva los milisegundos y verifica el monto repetido de la recarga o el identificador de cliente o contrato. No devuelvas datos del proveedor, nombres, números de teléfono ni identificadores de contrato. Los recibos pagados con tarjeta, los textos finales desconocidos y las secciones de pago adicionales requieren revisión. Podría haber también una alerta de tarjeta por el mismo recibo.
- `bac.code.v1` y `bac.withdrawal.v1`: generar un código de retiro no es un débito. Un retiro confirmado indica una salida de efectivo de una cuenta sin especificar. No se dispone de la terminación de la cuenta ni de la referencia bancaria. El consumidor debe preguntar cuál es la cuenta de origen en lugar de adivinarla o usar el identificador del evento como referencia bancaria.

Las horas son locales y se conservan tal como aparecen, sin deducir la diferencia horaria respecto a UTC. Los avisos no demuestran titularidad, autenticidad ni liquidación definitiva.

## Banco Nacional — Voucher Digital

`bn.voucher.v1` adapta [la plantilla de Movo](https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bnVoucher.js). Se verificó con los ejemplos originales y una muestra autorizada. Solo se considera el remitente `bncontacto@bncr.fi.cr` con el asunto `Voucher Digital`. Esto permite seleccionar la plantilla, no autenticar el correo.

Exige que el texto indique una compra, que se repitan el comercio y la fecha y hora, que la tarjeta esté enmascarada, que la autorización y la referencia sean numéricas, que se especifique CRC o USD y que el pie de página sea reconocible. Conserva la hora local con precisión de minutos sin inventar una zona horaria. Se omite el código de país al final del nombre del comercio (`CR` o tres letras), pero se conserva la ciudad. Tanto el formato original con AM/PM como el más reciente con `COMPRA realizada` y la hora `HH:MM` repetida usan referencias de 8 o 12 dígitos. Compara el nombre completo del mes con su abreviatura en español o inglés. Si el nombre repetido del comercio incluye una descripción de pago programado, prevalece el texto que indica expresamente una compra. No se exportan la autorización ni el destinatario. Otras operaciones, incluidos los rechazos y reembolsos, requieren revisión. Un comprobante de compra no demuestra que la transacción se haya liquidado.

Solo `Voucher Digital` genera cargos a tarjetas del BN. Cada comprobante de compra válido representa un débito distinto a la tarjeta, aunque coincidan el comercio, la fecha y el monto. No deduzcas quién es el beneficiario a partir de `BN PAR` ni concilies los mensajes entre sí. Un recibo sin voucher no genera un cargo a la tarjeta. Las transferencias se procesan por separado.

## Banco Nacional — transferencias electrónicas

`bn.transfer.v1` solo informa de un crédito recibido si el aviso indica expresamente que se trata de una transferencia **a tu cuenta**. El comprobante de formato fijo del BNCR usa `bncontacto@bncr.fi.cr`; los comprobantes con fecha usan `bncontactodigital@bncr.fi.cr`. La hora del asunto debe coincidir con la del cuerpo del mensaje hasta el segundo. Los asuntos antiguos con formato de 12 horas usan mes/día, no día/mes. La salida incluye el nombre de quien envía los fondos, la terminación de la cuenta de destino, el concepto, la referencia, la hora local y un monto indicado expresamente en colones. Para estas transferencias recibidas solo se confirmó CRC. Las comprobaciones de contradicciones en el texto libre son heurísticas. El aviso no demuestra que la transacción se haya liquidado ni quién es titular del buzón.

`bn.dtr.v1` reconoce las confirmaciones de operaciones SINPE DTR procesadas, pero solo devuelve `needs_review` / `unclear_direction`: conocer el destino no basta para determinar qué lado de la transferencia registrar. No cuentes el aviso como otra transacción.

## MultiMoney Costa Rica

Plantillas originales para `multimoneycr@multimoney.com`. Conserva la hora local con segundos, no la hora de entrega del correo. Los montos siguen las reglas comunes de los campos monetarios descritas arriba. No uses el nombre, la descripción ni una referencia bancaria como prueba de titularidad de la cuenta.

- `multimoney.card.v1`: dos formatos de compra con Visa en CRC (`Compraste con tu multimoney VISA`, `Tu compra fue realizada`). El monto de la compra y el total deben coincidir. Ni la cuota ni la fecha de vencimiento corresponden a la compra. Estos formatos no incluyen la terminación de la tarjeta ni una referencia de transacción. Envía estos casos por separado para confirmar la cuenta. Los reversos, las cancelaciones, las monedas no admitidas y los totales contradictorios no se consideran compras.
- `multimoney.transfer.v1`: `¡Transferencia Exitosa!` y `Transacción realizada` exigen CRC/¢ o USD/$, fecha y hora locales y una referencia de 25 dígitos. Los avisos que indican expresamente la recepción de fondos son créditos. En el formato de dos cuentas `Notificación de transferencia`, si el campo `Concepto` es igual a `INVERSIÓN VISTA SMART` o contiene ese texto, se trata de un depósito en MultiMoney. La moneda de ambas cuentas debe coincidir con la del monto. Los créditos con dos cuentas incluyen ambos titulares, ambas terminaciones y el concepto. Los demás avisos de dos cuentas que no indican el sentido del movimiento quedan en revisión. Solo el formato que indica expresamente un débito en tiempo real identifica una transferencia enviada. Conserva la terminación de la cuenta de origen y el concepto, sin suponer un destino. Los avisos que mezclan monedas y los comprobantes antiguos sin fecha requieren revisión.

## Davivienda

La plantilla original `davivienda.authorization.v1` procesa los avisos `Davivienda Autorizaciones` de `costarica_clientes@davivienda.cr`: el formato VISA DORA con terminación de tarjeta enmascarada, precisión de minutos y referencia de 12 dígitos. Las verificaciones privadas confirmaron `Colones` (CRC) y `Dolares US` (USD). La unidad indicada determina la moneda, no el texto del comercio. Las reglas para interpretar la descripción del comercio en CRC no cambian. Las descripciones en USD no requieren una puntuación específica. Se siguen comprobando el formato completo y la seguridad del texto del comercio. El número de autorización se compara en privado entre las versiones del mensaje. Una autorización no equivale a una liquidación.

Las tres plantillas siguientes se basan en [los avisos ficticios de Movo](https://github.com/jbrown230/Movo/tree/4352efcd7063722c6ae268f5d2318bd62d28ec61/tests/fixtures/davivienda-html). Solo los mensajes de `bancavirtual@davivienda.cr` se dirigen a estas tres plantillas. El asunto selecciona el formato. En los avisos de movimientos de cuenta y compras cuyo asunto incluye la fecha, esta debe coincidir con la del cuerpo, pero no hace falta que coincida la hora exacta de la notificación. Si un aviso se retrasa y llega después de la medianoche del día de la transacción, requiere revisión. Conserva la hora local con segundos, la referencia numérica y la moneda indicada expresamente, CRC o USD. Las verificaciones privadas de movimientos de cuenta abarcaron ambas monedas, pero no validaron todas las variantes de la fuente original.

- `davivienda.account.v1`: débito o crédito explícito en una cuenta de ahorros, incluidos los intereses. Conserva la referencia de siete dígitos de Movo y acepta también la variante observada de seis dígitos y la hora de un solo dígito en el asunto. Un débito identificado expresamente como `Pago tarjeta` queda en revisión (`possible_card_repayment`). El concepto de un SINPE por sí solo no identifica a la contraparte ni demuestra titularidad. Exporta solo la terminación de la cuenta, no el concepto ni el nombre del cliente.
- `davivienda.card.v1`: formato de compras con comercio, ubicación, autorización, tarjeta enmascarada, referencia y monto. Exporta el comercio y la terminación de la tarjeta, no la ubicación ni la autorización. Las comprobaciones del estado de la transacción en el texto libre son heurísticas. El aviso no demuestra que la transacción se haya liquidado.
- `davivienda.transfer.v1`: los comprobantes de transferencias entre dos cuentas solo generan `needs_review` / `unclear_direction`. A diferencia de Movo, no deduzcas la titularidad por la coincidencia de nombres ni registres otro crédito basándote solo en el destino.

Los demás formatos, incluidos los avisos de inicio de sesión, cambio de dispositivo y retiro sin tarjeta, no generan movimientos al analizarse.

## BCR, Banco Popular y Wink

El punto de partida fueron [los ejemplos ficticios de Movo](https://github.com/jbrown230/Movo/tree/4352efcd7063722c6ae268f5d2318bd62d28ec61/tests/fixtures). Las verificaciones privadas adicionales que se describen a continuación se hicieron en modo de solo lectura. Ninguna muestra demuestra la autenticidad del remitente, la liquidación de una transacción ni la cobertura general de los formatos.

### Banco de Costa Rica

- `bcr.card.v1`: las filas aprobadas en CRC o USD incluyen una referencia, el comercio, la terminación de la tarjeta y la hora local con segundos. Conserva cada fila por separado, aunque se repitan los montos. Los rechazos explícitos se ignoran. Las monedas no admitidas y las filas que no se pueden interpretar con seguridad requieren revisión. Las compras aprobadas y las tablas mixtas se probaron con ejemplos ficticios. En privado solo se verificó un rechazo.
- `bcr.sinpe.v1`: solo para revisión. Los avisos móviles de ejemplo omiten la moneda. No deduzcas que es CRC por el nombre del servicio.

### Banco Popular

- `popular.card.v1`: ciertas alertas de tarjetas de crédito Visa en CRC o USD. Conserva la hora local con precisión de minutos y la descripción del comercio, incluida la ubicación. Solo se admiten ciertas combinaciones de remitente y asunto, expresiones sobre la tarjeta y pies de página de soporte. Los avisos antiguos y las alertas de tarjetas de débito que no se ajusten a esos formatos requieren revisión.
- `popular.account.v1`: créditos y débitos explícitos en cuenta con terminación enmascarada, hora local con precisión de minutos y referencia numérica de 25 dígitos. Para débitos en CRC también se admite `FT` seguido de cinco dígitos y cinco letras ASCII mayúsculas. Las demás referencias requieren revisión. Algunas alertas de tarjeta y de cuenta se verificaron en privado.
- `popular.sinpe.v1`: crédito recibido y aplicado a la cuenta de destino enmascarada. `popular.mobile.v1`: débito móvil en CRC por un envío ya aplicado, con datos coincidentes en el resumen y el detalle y una comisión de cero. El débito móvil no incluye la terminación de la cuenta. No uses el teléfono para determinar a qué cuenta corresponde. Ambos formatos de SINPE conservan los nombres de origen y destino y la descripción (`concept`), incluidos los recortes de texto o guiones bajos que use el banco. El formato de recepción también incluye las terminaciones de ambas cuentas. Estos formatos se probaron con datos de prueba predefinidos. Los avisos DTR genéricos y los que solo incluyen el comprobante como adjunto siguen sin procesarse: una alerta de cuenta podría referirse a los mismos fondos. Concilia los avisos antes de registrar el movimiento.

### Wink (solo ejemplos ficticios)

`wink.sinpe_received.v1` exige que la moneda se indique expresamente, que haya un número de comprobante y que la hora del asunto coincida con la del cuerpo. No se incluye un identificador de cuenta. `wink.sinpe_sent.v1` y `wink.payment.v1` requieren revisión porque el cuerpo no incluye la hora de la transacción. `wink.card.v1` requiere revisión porque el ejemplo omite la moneda. No sustituyas los datos faltantes por la hora de entrega del correo, una cuenta predeterminada ni una moneda predeterminada.

## Formatos aún no admitidos

Esta versión preliminar no abarca otros emisores, otros formatos de transferencia, movimientos de cuenta genéricos, comprobantes en PDF, estados de cuenta ni mensajes reenviados. No interpretes la ausencia de un evento como prueba de que no hubo una transacción.

## Avisos y comprobantes que no generan asientos

Estos clasificadores de Bancartero usan indicadores del remitente, el asunto y el cuerpo del mensaje que se verificaron en una muestra autorizada. No generan movimientos ni exponen campos financieros. `ignored` significa que no hay una transacción aparte que registrar, no que la alerta carezca de importancia.

- `promerica.login.v1`: ignora el aviso solo si el asunto de inicio de sesión coincide exactamente y el mensaje incluye indicadores de acceso móvil exitoso, dispositivo, canal, fecha y hora. El asunto antiguo se reconoce por sus bytes originales en Latin-1, no por caracteres de sustitución.
- BAC, BN, Davivienda y Banco Popular: inicios de sesión. También se reconocen los estados de cuenta del BN y los cambios de seguridad de Davivienda y el Banco Popular. Si se detectan etiquetas de transacción o indicadores de moneda, es posible que el aviso no se ignore. Se comprueban formatos concretos; no se trata de un clasificador general de texto libre.
- Pagos de servicios del BN: ignora los recibos reconocidos, tengan o no una indicación de pago con tarjeta o un voucher que coincida. Compara el texto visible de las distintas versiones. Antes de compararlas, interpreta las tablas HTML que aparezcan como código literal en la parte de texto plano para obtener el texto visible.
- Los canjes de recompensas del BAC no demuestran que se haya aplicado un crédito y quedan en revisión.
- Los avisos de mantenimiento, restablecimiento, actualización de datos y comparación de tipos de cambio de MultiMoney quedan en revisión. Las cotizaciones no son compras ni conversiones de moneda.

Compara en privado las versiones decodificadas. Las diferencias pueden generar `conflicting_bodies` incluso si se reconoce el aviso. Esto incluye las diferencias en los valores de pago visibles y las discrepancias observadas en los avisos de MultiMoney.
