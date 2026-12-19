"""BAC local receipt: direction is relative to the explicitly named destination."""

# Independent Bancartero implementation. Format description only:
# https://github.com/sebascrugu/finanzas-email-tracker/blob/c883b42b611417b4aa4a0202beb2d891bab890be/src/finanzas_tracker/parsers/bac_parser.py

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

from .common import _FUTURE

_FOOTER = re.compile(
    r" Muchas Gracias\. Este mensaje es generado por un sistema automático, "
    r"agradecemos no responder a su dirección\. Si necesita ayuda por favor dirija su "
    r"consulta a Servicio al Cliente al teléfono [0-9]{4}-[0-9]{4}\. Nota Importante: "
    r"Para recibir un comprobante con validez legal solicítelo en cualquiera de nuestras "
    r"sucursales\. Enviado desde Banca en Línea Descarga nuestras apps [0-9]{4} © "
    r"BAC International Bank\. Todos los derechos reservados\.$"
)
_UNSAFE = re.compile(
    rf"{_FUTURE}|"
    r"\b(?:no\b|rechaz|revers|anulad|pendiente|fallid|devolu|deneg|cancel|debit|acredit|"
    r"revert|reembols|negad|declin|fall|devuelt|sinpe|estado|d[eé]bito|cr[eé]dito|"
    r"transferencia|cuenta|referencia|monto|crc\b|usd\b|eur\b|colones|d[oó]lares)|[₡$€]|\d(?:[.,]\d|\s+\d{3}\b)",
    re.IGNORECASE,
)


def matches(subject: str) -> bool:
    prefix = "Notificación de transferencia de: "
    return (
        subject.startswith(prefix)
        and bool(subject[len(prefix) :].strip())
        and not _UNSAFE.search(subject[len(prefix) :])
    )


_RECEIPT = re.compile(
    r"(?:(?:Notificación de Transferencia Local ){1,2}Estimado\(a\) ([^:]{1,160}): )?"
    r"BAC Credomatic le comunica que ([^:;]{1,160}?) realizó una transferencia "
    r"electrónica a su cuenta N° ?\*{3,18}([0-9]{4})\. "
    r"La transferencia se realizó el día ([0-9]{2}-[0-9]{2}-[0-9]{4}) "
    r"a las ([0-9]{2}:[0-9]{2}:[0-9]{2}) horas; por un monto de "
    rf"({NUMBER}) "
    r"(CRC|USD), por concepto de: (.{1,200}?) El número de referencia es ([0-9]{1,25})\.?"
)


def parse_local(text: str) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    match = _RECEIPT.fullmatch(_FOOTER.sub("", line))
    if not match:
        return []
    recipient, origin, suffix, date, time, money, currency, concept, reference = match.groups()
    invalid = [{"status": "needs_review", "reason": "invalid_transfer"}]
    original_concept = concept
    if not any(ch.isdigit() for ch in concept):
        echo = r" (?:USD|d[oó]lares)$" if currency == "USD" else r" (?:CRC|colones)$"
        concept = re.sub(echo, "", concept.strip('"'), flags=re.IGNORECASE)
    if any(_UNSAFE.search(s) for s in (recipient or "", origin, concept)):
        return invalid
    try:
        amount = canonical(money)
        stamp = datetime.strptime(f"{date} {time}", "%d-%m-%Y %H:%M:%S")
    except ValueError:
        return invalid
    return [
        {
            "status": "parsed",
            "direction": "credit",
            "account_last4": suffix,
            "_source_name": origin,
            "_concept": original_concept,
            "amount": amount,
            "amount_raw": money,
            "currency": currency,
            "reference": reference,
            "local_time": stamp.isoformat(),
            "_evidence": sha256(line.encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="bac.local.v1",
    parse=parse_local,
    kind="transfer",
    direction="credit",
    shape="named_credit",
    subject=matches,
    senders=frozenset({"notificaciones@baccredomatic.com"}),
)
