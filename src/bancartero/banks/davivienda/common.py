"""Shared fields for the Movo Davivienda fixtures (see THIRD_PARTY_NOTICES)."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.money import NUMBER, canonical, compact

HEADER = r"Estimado\(a\) Cliente (?P<name>[^:@]{1,120}) Davivienda le informa que se realizó "
TIME = r"(?P<time>[0-9]{2}/[0-9]{2}/[0-9]{4}, a las [0-9]{2}:[0-9]{2}:[0-9]{2})"
MONEY = rf"Monto: (?P<currency>CRC|USD) (?P<amount>{NUMBER})"
SUBJECT_TIME = r"[0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}"
_FOOTER = "En Davivienda estamos a su servicio. Este mensaje es generado automáticamente. Si usted no reconoce esta transacción, por favor comuníquese de inmediato a través de cualquiera de los siguientes canales: Teléfono Rojo: 2287-1111 Chat de atención en línea Correo electrónico: CostaRica_Clientes@davivienda.cr"
_CARD_FOOTER = _FOOTER.replace("es generado", "ha sido generado").replace(
    "atención en línea", "Atención en Línea"
)
_UNSAFE = re.compile(
    r"rechaz|declin|deneg|revers|revert|extorn|contracargo|anul|cancel|devuelt|devol|reembols|pendiente|fallid|negad|"
    r"diferid|programad|agendad|futur|suspend|aplicar|acreditar|procesar|ma[ñn]ana|en proceso|"
    r"reintegro|refund|declin|retiro|sin\s*aprobar|fall[oó]|cr[eé]dito|en espera|(?:pago|abono) (?:de|a) tarjeta|"
    r"no\s*(?:autoriz|aprob|proces|realiz|aplic|acredit)|\b(?:no|nunca|jam[aá]s|tampoco|monto|referencia|estado|"
    r"d[eé]bito|crc|usd|eur|colones|d[oó]lares)\b|[₡$€]|[0-9][.,][0-9]",
    re.IGNORECASE,
)


def headers_match(sender: str, subject: str, row: dict[str, str]) -> bool:
    match = re.search(SUBJECT_TIME, subject)
    if not match:
        return subject == "Notificación por transacción de Davivienda"
    # Notification time can lag the body; fixtures even use 23:xx PM.
    try:
        notice = datetime.strptime(match[0], "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return False
    return notice.date().isoformat() == row["local_time"][:10]


def fields(text: str, pattern: re.Pattern[str]) -> dict[str, str] | None:
    line = compact(normalize("NFC", text))
    for footer in (_FOOTER, _CARD_FOOTER):
        if line.endswith(" " + footer):
            line = line.removesuffix(" " + footer)
            break
    else:
        return None
    m = pattern.fullmatch(line)
    if not m:
        return None
    for key in ("name", "concept", "merchant", "city"):
        if key in pattern.groupindex:
            value = m[key]
            if (
                not any(c.isalpha() for c in value)
                or _UNSAFE.search(value)
                or sum(c.isdigit() for c in value) >= 13
            ):
                return None
    try:
        amount = canonical(m["amount"], limit=12)
        stamp = datetime.strptime(m["time"], "%d/%m/%Y, a las %H:%M:%S")
    except ValueError:
        return None
    row = {
        "status": "parsed",
        "local_time": stamp.isoformat(),
        "reference": m["ref"],
        "amount": amount,
        "amount_raw": m["amount"],
        "currency": m["currency"],
        "_evidence": sha256(line.encode()).hexdigest(),
    }
    if "merchant" in pattern.groupindex:
        row.update(merchant=m["merchant"], instrument_last4=m["suffix"])
    else:
        row.update(
            account_last4=m["suffix"],
            direction="credit" if m["action"] == "crédito" else "debit",
        )
    return row
