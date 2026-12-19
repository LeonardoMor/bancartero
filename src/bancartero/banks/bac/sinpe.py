"""BAC real-time SINPE transfers."""

# Original: Movo's BAC SINPE parser (MIT; see THIRD_PARTY_NOTICES).
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bacSinpe.js

import re
from datetime import date
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

from .common import _FUTURE, _NEGATIVE, _date

_SUBJECT = "Notificación de Transferencia SINPE"
_SUBJECTS = {
    _SUBJECT,
    "Notificación de Transferencia",
    "Notificación Transferencia SINPE Tiempo Real BAC SAN JOSE S.A",
}
_HEADER = rf"(?:BAC San José {_SUBJECT} )?(?:{_SUBJECT} )?(?:Hola:? (?P<name>[^:]+): )?"
_REAL_TIME = r"BAC le comunica que la transferencia SINPE en tiempo real "
_REFERENCE = r"con el número de referencia (?P<reference>[0-9]{25})"
_IBAN = r"CR[0-9]{4}(?:[0-9]{12}|(?-i:X{12}))[0-9]{4}"
_ACCOUNT = rf"cuenta IBAN (?P<account>{_IBAN}) "
_AMOUNT = rf"un monto de (?P<number>{NUMBER}) (?P<unit>Colones|D[oó]lares|CRC|USD)"
_VALUE = _ACCOUNT + "por " + _AMOUNT
_SOURCE = r", (?P<action>debitando) su " + _ACCOUNT + _AMOUNT
_STAMP = r"(?P<stamp>[0-9/]+ [0-9:]+ [ap]\. ?m\.)"
_END = (
    r"(?: Muchas gracias\.)?"
    # Allow the standard disclaimer, not arbitrary text after the timestamp.
    r"(?: Notas Importantes: (?:\.\.\.|"
    r"(?:La información mostrada en este comprobante no constituye un documento con validez legal\. "
    r"No necesita responder este mensaje, ya que es informativo y se genera de forma automática\. )?"
    r"En caso de que reciba un reporte de una transacción que usted no efectuó, "
    r"favor llamar inmediatamente al teléfono [0-9]{4}-[0-9]{4}\. "
    r"20[0-9]{2} © BAC International Bank\. Todos los derechos reservados\.))?"
)
_NOTICE = re.compile(
    _HEADER
    + _REAL_TIME
    + _REFERENCE
    + r", se (?P<action>acreditó en|debitó de) la "
    + _VALUE
    + r", por concepto de (?P<concept>.*?)Día y hora "
    + _STAMP
    + _END,
    re.IGNORECASE,
)
_DEBIT = re.compile(
    _HEADER
    + _REAL_TIME
    + _REFERENCE
    + r", (?P<action>debitando) su "
    + _VALUE
    + r"\. Día y hora: (?P<stamp>[0-9/]+ [0-9]{2}:[0-9]{2}:[0-9]{2} [ap]\. ?m\.) "
    r"fue aplicada correctamente\." + _END,
    re.IGNORECASE,
)
_RECEIVED = re.compile(
    _HEADER
    + r"BAC Credomatic le comunica que (?P<action>recibió) una transferencia SINPE "
    + _REFERENCE
    + " a su "
    + _VALUE
    + r" por concepto (?P<concept>.+?), la cual se aplicó "
    r"correctamente el día (?P<stamp>[0-9/]+ a las [0-9]{1,2}:[0-9]{2} [ap]m)\." + _END,
    re.IGNORECASE,
)

_CYCLE = re.compile(
    _HEADER
    + "BAC le comunica que la transferencia SINPE "
    + _REFERENCE
    + r", se aplicó con éxito en el ciclo del día (?P<cycle>[0-9]{1,2}/[0-9]{1,2}/[0-9]{4})"
    + _SOURCE
    + r", por concepto de (?P<concept>.+?)\. Día y hora "
    + _STAMP
    + _END,
    re.IGNORECASE,
)
_DESTINATION = re.compile(
    _HEADER
    + "BAC Credomatic le informa que la transferencia SINPE en tiempo real "
    + _REFERENCE
    + rf" se aplicó en la cuenta destino (?P<destination>{_IBAN}) el "
    r"(?P<stamp>[0-9/]+ a las [0-9]{1,2}:[0-9]{2} [ap]m)"
    + _SOURCE
    + r" por concepto de (?P<concept>.+?)\."
    + _END,
    re.IGNORECASE,
)

_REJECTED = re.compile(
    _HEADER
    + _REAL_TIME
    + _REFERENCE
    + ", con orden de débito a la "
    + _VALUE
    + r", fue rechazada por el siguiente motivo: (?P<concept>.+?)\. Día y hora: "
    + _STAMP
    + _END,
    re.IGNORECASE,
)

_CONFLICT = re.compile(
    rf"{_FUTURE}|"
    r"\d|[$₡€]|\b(?:referencia|cuenta|iban|monto|fecha|hora|estado|transferencia|"
    r"acredit|debit|aplic|aprobad|exitos|éxito|recibi|cr[eé]dito|d[eé]bito|revert|devuelt|cancel|fall|pendiente|"
    r"no\b|crc\b|usd\b|colones|d[oó]lares)",
    re.IGNORECASE,
)

_MEMO = re.compile(r"Para (?:[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+ )+(?:dolares|USD)\.", re.IGNORECASE)
_QUANTITY = re.compile(
    r"\b(?:cero|un[oa]?|dos|tres|cuatro|cinco|seis|siete|ocho|nueve|diez|once|doce|trece|"
    r"catorce|quince|dieci\w+|veint\w+|treinta|cuarenta|cincuenta|sesenta|setenta|ochenta|"
    r"noventa|cien\w*|\w+cientos|quinientos|mil\w*|medio|media)\b",
    re.IGNORECASE,
)


def parse_sinpe(text: str) -> list[dict[str, str]]:
    text = compact(normalize("NFC", text))
    if not re.search(
        rf"^(?:BAC San José )?{_SUBJECT}\b|"
        r"BAC (?:Credomatic )?le (?:comunica|informa) que (?:la|recibió una) transferencia SINPE\b",
        text,
        re.IGNORECASE,
    ):
        return []
    review = [{"status": "needs_review", "reason": "invalid_transfer"}]
    for layout in (_NOTICE, _DEBIT, _RECEIVED, _CYCLE, _DESTINATION, _REJECTED):
        if match := layout.fullmatch(text):
            break
    else:
        return review
    name, account = match["name"], match["account"]
    fields = match.groupdict()
    concept = fields.get("concept")
    destination = fields.get("destination")
    # Only a legacy CRC credit may describe dollars without quoting another amount.
    memo = concept.strip() if concept else ""
    if (
        layout is _NOTICE
        and match["action"].lower() == "acreditó en"
        and match["unit"].lower() == "colones"
        and _MEMO.fullmatch(memo)
        and not _QUANTITY.search(memo)
    ):
        memo = memo.rsplit(" ", 1)[0]
    for field in (name, memo):
        if field and (_NEGATIVE.search(field) or _CONFLICT.search(field)):
            return review
    try:
        currency = {"colones": "CRC", "dolares": "USD", "crc": "CRC", "usd": "USD"}[
            match["unit"].lower().replace("ó", "o")
        ]
        amount = canonical(match["number"])
        occurred_at = _date(match["stamp"].lower().replace(" a las ", " "))
        cycle = fields.get("cycle")
        if cycle and date.strptime(cycle, "%d/%m/%Y").isoformat() != occurred_at[:10]:
            return review
        if layout is _REJECTED:
            return [
                {
                    "status": "ignored",
                    "reason": "declined",
                    "_evidence": sha256(text.encode()).hexdigest(),
                }
            ]
        direction = {
            "acreditó en": "credit",
            "debitó de": "debit",
            "debitando": "debit",
            "recibió": "credit",
        }[match["action"].lower()]
    except KeyError, ValueError:
        return review
    row = {
        "status": "parsed",
        "direction": direction,
        "reference": match["reference"],
        "account_last4": account[-4:],
        "_evidence": sha256(
            f"{name}\0{account}\0{destination}\0{concept}".encode()
        ).hexdigest(),
        "amount": amount,
        "amount_raw": match["number"],
        "currency": currency,
        "occurred_at": occurred_at,
    }
    if concept and concept.strip():
        row["_concept"] = concept.strip()
    if destination:
        row["counterparty_account_last4"] = destination[-4:]
    return [row]


TEMPLATE = Template(
    id="bac.sinpe.v1",
    parse=parse_sinpe,
    kind="transfer",
    direction="from_row",
    shape="offset_transfer",
    subject=_SUBJECTS.__contains__,
    can_ignore=True,
)
