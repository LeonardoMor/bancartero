# Original Bancartero parser based on Movo's synthetic BCR card layouts.
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bcrCard.js

import re
from datetime import datetime
from hashlib import sha256

from bancartero.banks import Template
from bancartero.mail import HTMLText
from bancartero.money import NUMBER, canonical, compact

SENDERS = frozenset({"bcrtarjestcta@bancobcr.com"})
_COLUMNS = "Fecha Autorización No.Referencia Monto Moneda Comercio Estado"
_HEADER = re.compile(
    r"(?:SOMOS EL BANCO DE COSTA RICA )?Transacciones en su tarjeta BCR: "
    r"(?:\*{4}-){3}([0-9]{4}) "
    r"(?:Estimado \(a\) cliente: Le informamos la siguiente transacción realizada con su tarjeta BCR : )?"
    r"(?:Información Adicional Si aún no es usuario de la página web transaccional le invitamos "
    r"a hacerlo a través de formulario digital ubicado en nuestro sitio web y el App BCR Móvil\. )?"
    r"(?:Detalle de Transacciones )?" + re.escape(_COLUMNS)
)
_FOOTER = re.compile(
    r"En caso de dudas respecto a las transacciones notificadas, escribir al WhatsApp "
    r"(?:2211-1135 )?y utilice las opciones disponibles\."
)
_ROW = re.compile(
    r"(?P<date>[0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2}) "
    r"([0-9]{6}(?:[0-9]{2})?) (?P<reference>[0-9]{12}) "
    rf"(?P<amount>{NUMBER}) "
    r"(?P<currency>COLONES|US DOLLAR|CORDOBA ORO|[A-Z]{3}) "
    r"(?P<merchant>[^:@]{1,120}) (?P<status>Aprobada|Negada)"
)
_UNSAFE = re.compile(
    r"(?:extorn|no\s*autoriz|no\s*aprobad|pago de tarjeta|negad|deneg|aprobad|rechaz|declin|anul|cancel|revers|revert|pendiente|fallid|"
    r"devol|devuelt|reembols|reintegro|refund|contracargo|retiro|transferencia|abono|"
    r"acredit|cr[eé]dito|estado|monto|referencia|\bno\b|sin aprobar|crc\b|usd\b|nio\b|"
    r"eur\b|colones|us dollar|cordoba)|[₡$€]|[0-9][.,][0-9]",
    re.IGNORECASE,
)


def _row(raw: str, suffix: str, *, html: bool) -> dict[str, str]:
    cells = tuple(compact(c) for c in raw.split("\t"))
    line = " ".join(cells).strip()
    review = {"status": "needs_review", "reason": "invalid_card_purchase"}
    match = _ROW.fullmatch(line)
    if not match:
        return review
    if "\t" in raw:
        # HTML marks the start of every cell; plain text uses tabs between cells.
        expected = ("", *match.groups()) if html else match.groups()
        if cells != expected:
            return review
    merchant = match["merchant"]
    if (
        not merchant.isprintable()
        or not any(c.isalpha() for c in merchant)
        or sum(c.isdigit() for c in merchant) >= 13
        or _UNSAFE.search(merchant)
    ):
        return review
    try:
        amount = canonical(match["amount"], grouping=",", limit=12)
        stamp = datetime.strptime(match["date"], "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return review
    currency = {"COLONES": "CRC", "CRC": "CRC", "US DOLLAR": "USD", "USD": "USD"}.get(
        match["currency"]
    )
    if not currency:
        return {"status": "needs_review", "reason": "unsupported_currency"}
    if match["status"] == "Negada":
        return {"status": "ignored", "reason": "declined"}
    return {
        "status": "parsed",
        "amount": amount,
        "amount_raw": match["amount"],
        "currency": currency,
        "merchant": merchant,
        "local_time": stamp.isoformat(),
        "instrument_last4": suffix,
        "reference": match["reference"],
    }


def parse(text: str) -> list[dict[str, str]]:
    if "Transacciones en su tarjeta BCR" not in text:
        return []
    source = text.cell_lines if isinstance(text, HTMLText) else text.splitlines()
    lines = [line.strip(" ") for line in source if line.strip()]
    if _FOOTER.fullmatch(" ".join(lines[-1].split())):
        lines.pop()
    for index, line in enumerate(lines):
        if " ".join(line.split()) == _COLUMNS:
            header = _HEADER.fullmatch(" ".join(" ".join(lines[: index + 1]).split()))
            rows = lines[index + 1 :]
            if header and rows and all(re.match(r"[0-9]+/", row.lstrip()) for row in rows):
                return [
                    _row(row, header[1], html=isinstance(text, HTMLText))
                    | {
                        "_evidence": sha256(
                            (header[1] + " ".join(row.split())).encode()
                        ).hexdigest()
                    }
                    for row in rows
                ]
            break
    return [
        {
            "status": "needs_review",
            "reason": "invalid_card_purchase",
            "_evidence": sha256(text.encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="bcr.card.v1",
    parse=parse,
    kind="card_purchase",
    direction="debit",
    shape="card_seconds_ref12",
    subject="Notificación de Transacciones BCR",
    senders=SENDERS,
    can_ignore=True,
)
