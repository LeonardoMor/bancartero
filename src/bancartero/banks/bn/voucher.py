"""Banco Nacional digital purchase vouchers; see THIRD_PARTY_NOTICES."""

# Adapted from https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bnVoucher.js
import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template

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
    r"al teléfono [0-9]{4}-[0-9]{4}\. Muchas gracias$"
)
_UNSAFE = re.compile(
    # HTML cells can join a status to the preceding word without a separator.
    r"rechaz|deneg|negad|declin|revers|anul|devol|devuelt|revert|extorn|"
    r"reintegr|reembols|refund|pendiente|cancel|"
    r"fallid|no ?aprobad|no ?autoriz|retenid|programad|\b(?:no\b|estado|total\b|monto|comprobante|autoriz|retir|"
    r"crc\b|usd\b|eur\b)|[₡$€]",
    re.IGNORECASE,
)
_RECEIPT = re.compile(
    r"Estimado señor\(a\): (?P<name>[^\d:@]{1,120}) Reciba un cordial saludo de parte del Banco Nacional\. "
    r"Por este medio le hacemos llegar el comprobante de Compra ?realizada en "
    r"(?P<merchant>[^:@]{1,128}) (?P<country>[A-Z]{3}) el (?P<day>[0-9]{1,2}) de "
    r"(?P<month>[A-Za-z]{4,10}) de (?P<year>[0-9]{4}) ?a las "
    r"(?P<clock>[0-9]{1,2}:[0-9]{2} [ap]\.m\.) (?P=merchant) (?P=country) "
    r"(?P<short>[A-Za-z]{3}) (?P=day), (?P=year) - (?P=clock) "
    r"(?P<brand>MASTERCARD|VISA) ?\*{4,15}(?P<suffix>[0-9]{4}) "
    r"NRO\. AUT: (?P<auth>[0-9]{6}) REF: (?P<ref>[0-9]{8}) TOTAL: (?P<currency>CRC|USD) "
    r"(?P<integer>0|[1-9][0-9]{0,11}|[1-9][0-9]{0,2}(?:,[0-9]{3}){1,3}(?=\.)|"
    r"[1-9][0-9]{0,2}(?:\.[0-9]{3}){1,3}(?=,))[.,](?P<cents>[0-9]{2})"
)


def parse_voucher(text: str) -> list[dict[str, str]]:
    line = _HELP.sub("", " ".join(normalize("NFC", text).split()))
    review = [{"status": "needs_review", "reason": "invalid_voucher"}]
    if not line.endswith(" " + _FOOTER):
        return review
    m = _RECEIPT.fullmatch(line.removesuffix(" " + _FOOTER))
    if not m or _UNSAFE.search(m["name"]) or _UNSAFE.search(m["merchant"]):
        return review
    if (
        not any(c.isalpha() for c in m["merchant"])
        or sum(c.isdigit() for c in m["merchant"]) >= 13
    ):
        return review
    try:
        month = _MONTHS.index(m["month"].lower().replace("setiembre", "septiembre")) + 1
        if _SHORT[month - 1] != m["short"].lower():
            return review
        hour, minute = int(m["clock"].split(":")[0]), int(m["clock"].split(":")[1][:2])
        if not 1 <= hour <= 12:
            return review
        hour = hour % 12 + (12 if m["clock"].endswith("p.m.") else 0)
        date = datetime(int(m["year"]), month, int(m["day"]), hour, minute)
    except ValueError:
        return review
    amount = re.sub(r"[.,]", "", m["integer"]) + "." + m["cents"]
    if amount == "0.00":
        return review
    return [
        {
            "status": "parsed",
            "merchant": m["merchant"],
            "instrument_last4": m["suffix"],
            "amount": amount,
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
