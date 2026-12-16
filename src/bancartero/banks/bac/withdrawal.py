"""Original Bancartero parser: only a redeemed code represents a withdrawal."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

from .common import _FUTURE, _NEGATIVE

_UNSAFE = re.compile(
    rf"{_FUTURE}|\b(?:no\b(?! responder)|pendiente|cancel|fall|revert|devuelt|estado|"
    r"monto|referencia|(?<!código de )retiro|retiró|retirad|completó|exitos|ejecutó|"
    r"validez|saldo|cuenta|comisión|débito|crédito|"
    r"crc\b|usd\b|eur\b|colones|dólares)|[₡$€]|\d(?:[.,]\d|\s+\d{3}\b)|:(?!//)",
    re.IGNORECASE,
)

_GREETING = r"Estimado\(a\) ([^:]{1,160}): BAC(?: Credomatic)? le informa "
_AMOUNT = rf"Monto: ({NUMBER}) (?a:(CRC|USD)) "
_DESCRIPTION = r"Descripción del código creado: ([^:]{1,80}?)"
_STANDARD = re.compile(
    r" (?:¿Tiene dudas sobre esta transacción\? Puede encontrar ayuda y más información en "
    r"nuestro Centro de Ayuda o contactarnos vía WhatsApp al \+[0-9]{3} [0-9]{4}-[0-9]{4} "
    r"o teléfono \+[0-9]{3} [0-9]{4}-[0-9]{4}\. Recuerde que nunca le solicitaremos "
    r"información personal ni de sus productos por ningún medio de contacto\. "
    r"Este mensaje es generado por un sistema automático, agradecemos no responder a esta "
    r"dirección\. Descarga nuestra Banca Móvil Todos los derechos reservados\. 20[0-9]{2}\. "
    r"|Este mensaje es generado por un sistema automático, agradecemos no responder a su "
    r"dirección\. Este mensaje es un servicio gratuito de BAC Credomatic, en caso de que "
    r"reciba un reporte de una transacción que usted no efectuó, favor llamar inmediatamente "
    r"al teléfono correspondiente a su país: (?:[a-záéíóúñ ]{1,20}\([0-9]{3}\) [0-9]{3,4}-[0-9]{4,5} · ){5}"
    r"Panamá\([0-9]{3}\) [0-9]{3,4}-[0-9]{4,5}\. Descarga nuestras apps 20[0-9]{2} )"
    r"© BAC International Bank\. Todos los derechos reservados\.?$",
    re.IGNORECASE,
)
_REMINDER = re.compile(
    r" Recuerde que para retirar el dinero en el cajero deberá utilizar el código creado "
    r"en su aplicación Banca Móvil y deberá indicar el monto exacto por el cual fue creado\. "
    r"Importante: Si usted no creó este código por favor comuníquese con servicio al cliente "
    r"inmediatamente\. Nunca le solicitaremos este código por correo electrónico, llamada "
    r"telefónica o chats de BAC(?: Credomatic)?\. El uso es únicamente para hacer el retiro "
    r"de dinero sin tarjeta\. Muchas gracias\. \* El código será v[áa]lido únicamente para ser "
    r"utilizado por el día de hoy en que fue creado, si es utilizado el día de mañana no será válido\.$",
    re.IGNORECASE,
)
_SHORT = re.compile(
    r" (?:¿Tiene dudas sobre esta transacción\? Llame al [0-9]{4}-[0-9]{4}\."
    r"|Este mensaje es generado por un (?:sistema|servicio) automático(?:, agradecemos no responder)?\.)$"
)
_CONFIRMED = re.compile(
    rf"Aviso: Retiro sin tarjeta exitoso {_GREETING}"
    r"se retiró éxitosamente dinero sin tarjeta para el código que usted creó "
    rf"con las siguientes características: {_AMOUNT}"
    r"Fecha y hora en qué se retiró el dinero: "
    r"([0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}) "
    rf"{_DESCRIPTION} Lugar donde se retiró el dinero: ([^:]{{1,160}}) Muchas gracias\.",
    re.IGNORECASE,
)
_CREATED = re.compile(
    rf"Aviso: Creación retiro sin tarjeta {_GREETING}"
    r"que creó un código que puede ser utilizado para retirar dinero sin tarjeta\. "
    rf"El código tiene las siguientes características: {_AMOUNT}"
    rf"Validez: Para ser retirado el ([0-9]{{1,2}}/[0-9]{{2}}/[0-9]{{4}}) ?\* {_DESCRIPTION}"
    r"(?: Recuerde:? (.+))?",
    re.IGNORECASE,
)


def parse_withdrawal(text: str, *, creation: bool = False) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    line = line.removeprefix("Notificación de retiro sin tarjeta ")
    body = _STANDARD.sub("", line) if _STANDARD.search(line) else _SHORT.sub("", line)
    match = (
        _CREATED.fullmatch(_REMINDER.sub("", body)) if creation else _CONFIRMED.fullmatch(body)
    )
    if not match:
        return []
    name, money, currency, stamp, description, detail = match.groups("")
    if description.casefold() != "retiro sin tarjeta" and (
        not re.fullmatch(r"[^\W\d_]+(?:[ -][^\W\d_]+)*", description)
        or _NEGATIVE.search(description)
        or _UNSAFE.search(description)
    ):
        return []
    if not name[0].isalpha() or (match.re is _CONFIRMED and not any(map(str.isalpha, detail))):
        return []
    if any(_NEGATIVE.search(s) or _UNSAFE.search(s) for s in (name, detail)):
        return []
    try:
        amount = canonical(money, grouping=",")
        if match.re is _CREATED:
            datetime.strptime(stamp, "%d/%m/%Y")
            return [
                {
                    "status": "ignored",
                    "reason": "code_created",
                    "_evidence": sha256(body.encode()).hexdigest(),
                }
            ]
        local_time = datetime.strptime(stamp, "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return []
    return [
        {
            "status": "parsed",
            "_evidence": sha256(body.encode()).hexdigest(),
            "amount": amount,
            "amount_raw": money,
            "currency": currency.upper(),
            "local_time": local_time.isoformat(),
        }
    ]


TEMPLATE = Template(
    id="bac.withdrawal.v1",
    parse=parse_withdrawal,
    kind="cash_withdrawal",
    direction="debit",
    shape="local_cash",
    subject=lambda subject: subject.casefold() == "retiro sin tarjeta retirado",
    senders=frozenset({"alerta@baccredomatic.com", "notificacion@baccredomatic.com"}),
)

CODE = Template(
    id="bac.code.v1",
    parse=lambda text: parse_withdrawal(text, creation=True),
    kind="withdrawal_code",
    direction="none",
    shape="notice",
    can_ignore=True,
    subject=lambda subject: (
        normalize("NFC", subject).casefold() == "creación de retiro sin tarjeta"
    ),
    senders=TEMPLATE.senders,
)
