"""Reconstructed from a fictional Davivienda authorization notice."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template

from .common import _UNSAFE

_NOTICE = re.compile(
    r"Crédito Hipotecario Davivienda Davivienda S\.A\. : Estimado cliente: "
    r"Davivienda le informa de la transacción realizada en: "
    r"(?P<merchant>[A-ZÁÉÍÓÚÜÑ0-9 &.'-]{1,128}), el "
    r"(?P<time>[0-9]{2}/[0-9]{2}/[0-9]{4}, a las [0-9]{2}:[0-9]{2}), "
    r"con la tarjeta DAVIVIENDA VISA DORA terminada en \*(?P<suffix>[0-9]{4}), "
    r"Autorización #(?P<auth>[0-9]{6}), Ref#(?P<ref>[0-9]{12}), en Colones por "
    r"(?P<amount>(?:0|[1-9][0-9]{0,11})\.[0-9]{2}) "
    r"Para mayor información puede ingresar a Banca en Línea www\.davivienda\.cr "
    r"Para mayor información puede ingresar a nuestra Banca en Línea(?: -)+"
)


def parse_authorization(text: str) -> list[dict[str, str]]:
    line = " ".join(normalize("NFC", text).split())
    if "Davivienda le informa de la transacción realizada en:" not in line:
        return []
    review = [{"status": "needs_review", "reason": "invalid_authorization"}]
    m = _NOTICE.fullmatch(line)
    if not m or m["amount"] == "0.00":
        return review
    merchant = m["merchant"]
    if (
        merchant.endswith(" ")
        or not any(c.isalpha() for c in merchant)
        or sum(c.isdigit() for c in merchant) >= 13
        or _UNSAFE.search(merchant)
        or re.search(r"AUTORIZACI[ÓO]N|REF[0-9]|TRANSACCI[ÓO]N|VOID|CASHBACK", merchant)
    ):
        return review
    try:
        stamp = datetime.strptime(m["time"], "%d/%m/%Y, a las %H:%M")
    except ValueError:
        return review
    return [
        {
            "status": "parsed",
            "merchant": merchant,
            "local_time": stamp.isoformat(timespec="minutes"),
            "instrument_last4": m["suffix"],
            "reference": m["ref"],
            "currency": "CRC",
            "amount": m["amount"],
            "_evidence": sha256(m["auth"].encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="davivienda.authorization.v1",
    kind="card_purchase",
    direction="debit",
    shape="card_minutes_ref12",
    subject="Davivienda Autorizaciones",
    parse=parse_authorization,
)
