"""Original Bancartero parser for BAC account-funded service receipts."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template

from .common import _FUTURE, _NEGATIVE, _money

_HEADER = "Comprobante Pago de Servicios Comprobante de pago de servicios"
_RECEIPT = re.compile(
    r"Estimado\s*\(a\) cliente: Se ha realizado un pago de servicio de "
    r"(?P<service>[^:]{1,100}) desde Banca (?:Móvil|en Línea)\. "
    r"A continuación le adjuntamos el comprobante de pago: Alias: [^:]{0,80} ?"
    r"Descripción: (?P<description>[^:]{0,100}) ?(?:Teléfono: [0-9]{8} Monto a Cargar \(CRC\): (?P<load>[0-9]{1,10})|"
    r"Código de cliente: (?P<client>[0-9]{1,16})|Servicio: [0-9]+ Contrato: (?P<contract>[0-9]{1,16})) "
    r"Fecha de pago: (?P<date>[0-9]{4}-[0-9]{2}-[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}) "
    r"Número de autorización: (?P<ref>[0-9]{9}) Forma de pago: (?:\*{18}|\*{5}|[0-9]{5})(?P<last>[0-9]{4}) "
    r"Monto: (?P<amount>[0-9,]+\.[0-9]{2}) CRC"
    r"(?(client) Cliente: (?P=client))(?(contract) Contrato: (?P=contract))",
    re.IGNORECASE,
)
_FOOTER = re.compile(
    r" Por favor verifique su transacción en el histórico transaccional de nuestra Banca en Línea\. "
    r"Muchas Gracias\. Este mensaje es generado por un sistema automático, agradecemos no responder "
    r"a su dirección\. Si necesita ayuda por favor dirija su consulta a Servicio al Cliente\. "
    r"Nota Importante: Para recibir un comprobante con validez legal solicítelo en cualquiera de "
    r"nuestras sucursales\. Descarga nuestras apps 20[0-9]{2} © BAC International Bank\. "
    r"Todos los derechos reservados\.$",
    re.IGNORECASE,
)
_UNSAFE = re.compile(
    rf"{_FUTURE}|\b(?:no\b|pendiente|fallid|cancel|estado|revert|devuelt|sin efecto|USD|EUR|CRC\b)|[₡$]",
    re.IGNORECASE,
)


def parse_service(text: str) -> list[dict[str, str]]:
    line = " ".join(normalize("NFC", text).split())
    if not line.casefold().startswith(_HEADER.casefold()):
        return []
    review = [{"status": "needs_review", "reason": "invalid_service_payment"}]
    footer = _FOOTER.search(line)
    if not footer:
        return review
    body = line[len(_HEADER) : footer.start()].strip()
    match = _RECEIPT.fullmatch(body)
    if not match or _NEGATIVE.search(body) or _UNSAFE.search(body[: match.end("description")]):
        return review
    if bool(match["load"]) != match["service"].lower().startswith("recarga "):
        return review
    try:
        currency, amount = _money("CRC " + match["amount"])
        if match["load"] and amount != _money("CRC " + match["load"])[1]:
            return review
        stamp = datetime.fromisoformat(match["date"])
    except ValueError:
        return review
    return [
        {
            "status": "parsed",
            "currency": currency,
            "amount": amount,
            "reference": match["ref"],
            "account_last4": match["last"],
            "local_time": stamp.isoformat(timespec="milliseconds"),
            "_evidence": sha256(body.encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="bac.service.v1",
    parse=parse_service,
    kind="service_payment",
    direction="debit",
    shape="local_service",
    subject=lambda s: normalize("NFC", s).casefold() == "notificación de pago",
    senders=frozenset({"comprobante@baccredomatic.com"}),
)
