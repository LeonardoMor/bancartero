"""Banco Nacional digital purchase vouchers; see THIRD_PARTY_NOTICES."""

# Adapted from https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bnVoucher.js
import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

_MONTHS = [
    "enero",
    "febrero",
    "marzo",
    "abril",
    "mayo",
    "junio",
    "julio",
    "agosto",
    "septiembre",
    "octubre",
    "noviembre",
    "diciembre",
]
_SHORT = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_FOOTER = "Estimado cliente, esta notificación es generada de forma automática de acuerdo con lo establecido por el Banco Central de Costa Rica, en su Reglamento del Sistema de Tarjetas de Pago, por lo que agradecemos no responder este correo."
_HELP = re.compile(
    r" Con el fin de brindarle una mejor atención, le solicitamos que las consultas referentes "
    r"a tarjetas de crédito y débito sean dirigidas a nuestro CENTRO ESPECIALIZADO DE TARJETAS, "
    r"al teléfono [0-9]{4}-[0-9]{4} opción 1-1\. Para consultas relacionadas con cualquier otro "
    r"servicio del Banco Nacional, por favor, contacte a nuestro CENTRO DE LLAMADAS, "
    r"al teléfono [0-9]{4}-[0-9]{4}\. Muchas gracias\.?$"
)
_UNSAFE = re.compile(
    # HTML cells can join a status to the preceding word without a separator.
    r"rechaz|deneg|negad|declin|revers|anul|devol|devuelt|revert|extorn|"
    r"reintegr|reembols|refund|pendiente|cancel|"
    r"fallid|no ?aprobad|no ?autoriz|retenid|\b(?:no\b|estado|total\b|monto|comprobante|autoriz|retir|"
    r"crc\b|usd\b|eur\b)|[₡$€]",
    re.IGNORECASE,
)
_GREETING = r"Estimado señor\(a\): "
_INTRO = (
    r" Reciba un cordial saludo de parte del Banco Nacional\. "
    r"Por este medio le hacemos llegar el comprobante de "
)
_DATE = r"(?P<day>[0-9]{1,2}) de (?P<month>[A-Za-z]{4,10}) de (?P<year>[0-9]{4})"
_CARD = (
    r" (?P=merchant) (?P=country) (?P<short>[A-Za-z]{3}) (?P=day), (?P=year) - (?P=clock) "
    r"(?P<brand>MASTERCARD|VISA) ?\*{4,15}(?P<suffix>[0-9]{4}) "
    r"NRO\. AUT: (?P<auth>[0-9]{6}) REF: (?P<ref>[0-9]{8}(?:[0-9]{4})?) TOTAL: (?P<currency>CRC|USD) "
    rf"(?P<amount>{NUMBER})"
)
_RECEIPT = re.compile(
    _GREETING
    + r"(?P<name>[^\d:@]{1,120})"
    + _INTRO
    + r"Compra ?realizada en (?P<merchant>[^:@]{1,128}) (?P<country>[A-Z]{3}) el "
    + _DATE
    + r" ?a las (?P<clock>[0-9]{1,2}:[0-9]{2} [ap]\.m\.)"
    + _CARD
)
# In text/plain only the introductory fields are emphasized. Keep literal merchant stars.
_CURRENT = re.compile(
    _GREETING
    + r"(?P<em>\*?)(?P<name>[^\d:@*]{1,120})(?P=em)"
    + _INTRO
    + r"(?P=em)COMPRA(?P=em) realizada en (?P=em)(?P<merchant>[^:@]{1,128}) "
    r"(?P<country>CR|[A-Z]{3})(?P=em) el (?P=em)"
    + _DATE
    + r"(?P=em) a las (?P=em)(?P<clock>[0-9]{2}:[0-9]{2})(?P=em)"
    + _CARD
)


def parse_voucher(text: str) -> list[dict[str, str]]:
    line = _HELP.sub("", compact(normalize("NFC", text)))
    review = [{"status": "needs_review", "reason": "invalid_voucher"}]
    if not line.endswith(" " + _FOOTER):
        return review
    body = line.removesuffix(" " + _FOOTER)
    m = _CURRENT.fullmatch(body) or _RECEIPT.fullmatch(body)
    # The merchant describes the payee, not whether the purchase is scheduled.
    if not m or _UNSAFE.search(m["name"]) or _UNSAFE.search(m["merchant"]):
        return review
    if (
        not any(c.isalpha() for c in m["merchant"])
        or sum(c.isdigit() for c in m["merchant"]) >= 13
    ):
        return review
    try:
        amount = canonical(m["amount"], limit=12)
        month = _MONTHS.index(m["month"].lower().replace("setiembre", "septiembre")) + 1
        if m["short"].lower() not in (_SHORT[month - 1], _MONTHS[month - 1][:3]):
            return review
        hour, minute = int(m["clock"].split(":")[0]), int(m["clock"].split(":")[1][:2])
        if m.re is _RECEIPT:
            if not 1 <= hour <= 12:
                return review
            hour = hour % 12 + (12 if m["clock"].endswith("p.m.") else 0)
        date = datetime(int(m["year"]), month, int(m["day"]), hour, minute)
    except ValueError:
        return review
    return [
        {
            "status": "parsed",
            "merchant": m["merchant"],
            "instrument_last4": m["suffix"],
            "amount": amount,
            "amount_raw": m["amount"],
            "currency": m["currency"],
            "local_time": date.isoformat(timespec="minutes"),
            "reference": m["ref"],
            "_evidence": sha256(
                "|".join((m["brand"], m["auth"], m["country"], m["name"])).encode()
            ).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="bn.voucher.v1",
    subject="Voucher Digital",
    kind="card_purchase",
    direction="debit",
    shape="local_card",
    parse=parse_voucher,
)
