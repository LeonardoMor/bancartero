"""Davivienda authorizations based on observed CRC and USD layouts."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

from .common import _UNSAFE

_NOTICE = re.compile(
    r"Crédito Hipotecario Davivienda Davivienda S\.A\. : Estimado cliente: "
    r"Davivienda le informa de la transacción realizada en: "
    r"(?P<merchant>[A-Za-zÁÉÍÓÚÜÑ0-9 &.'*/+-]{1,128}), el "
    r"(?P<time>[0-9]{2}/[0-9]{2}/[0-9]{4}, a las [0-9]{2}:[0-9]{2}), "
    r"con la tarjeta DAVIVIENDA VISA DORA terminada en \*(?P<suffix>[0-9]{4}), "
    r"Autorización #(?P<auth>[0-9]{6}), Ref#(?P<ref>[0-9]{12}), en (?P<unit>Colones|Dolares US) por "
    rf"(?P<amount>{NUMBER}) "
    r"Para mayor información puede ingresar a Banca en Línea www\.davivienda\.cr "
    r"Para mayor información puede ingresar a nuestra Banca en Línea(?: -)+"
)


def parse_authorization(text: str) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    if "Davivienda le informa de la transacción realizada en:" not in line:
        return []
    review = [{"status": "needs_review", "reason": "invalid_authorization"}]
    m = _NOTICE.fullmatch(line)
    if not m:
        return review
    merchant = m["merchant"]
    # The CRC layout and the two observed USD descriptor forms differ.
    if m["unit"] == "Colones":
        if not re.fullmatch(r"[A-ZÁÉÍÓÚÜÑ0-9 &.'-]+", merchant):
            return review
    elif not (("/" in merchant and "." in merchant) or ("*" in merchant and "+" in merchant)):
        return review
    if (
        merchant.endswith(" ")
        or not any(c.isalpha() for c in merchant)
        or sum(c.isdigit() for c in merchant) >= 13
        or _UNSAFE.search(merchant)
        or re.search(
            r"AUTORIZACI[ÓO]N|REF[0-9]|TRANSACCI[ÓO]N|VOID|CASHBACK", merchant, re.IGNORECASE
        )
    ):
        return review
    try:
        amount = canonical(m["amount"], grouping=",", limit=12)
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
            "currency": "CRC" if m["unit"] == "Colones" else "USD",
            "amount": amount,
            "amount_raw": m["amount"],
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
