"""Original Bancartero parser for same-currency BAC card repayments."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

from .common import _FUTURE, _NEGATIVE

_UNSAFE = re.compile(
    rf"{_FUTURE}|\b(?:no\b|pendiente|fall|cancel|revert|devuelt|estado|pago|monto|referencia)",
    re.IGNORECASE,
)
_AMOUNT = rf"({NUMBER}) (?a:(CRC|USD))"

_RECEIPT = re.compile(
    r"Comprobante de pago de tarjeta BAC(?: ?- ?Credomatic)? "
    r"Comprobante de pago de tarjeta Tarjeta de crédito "
    r"Número: [0-9]{4}-[0-9]{2}\*\*-\*{4}-([0-9]{4}) Nombre: ([^:]{1,160}) "
    rf"Monto del pago: {_AMOUNT} "
    r"Cuenta origen Número: \*{5}([0-9]{4}) Nombre: ([^:]{1,160}) "
    rf"Monto del débito: {_AMOUNT} Tipo de cambio: 1\.00 "
    r"Referencia: ([0-9]{1,25}) Fecha de pago: "
    r"([0-9]{4}/[0-9]{2}/[0-9]{2} [0-9]{2}:[0-9]{2}:[0-9]{2})",
    re.IGNORECASE,
)


def parse_payment(text: str) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    if not line.casefold().startswith("comprobante de pago de tarjeta"):
        return []
    review = [{"status": "needs_review", "reason": "invalid_card_payment"}]
    match = _RECEIPT.fullmatch(line)
    if not match:
        return review
    card, holder, paid, currency, account, owner, debit, code, reference, stamp = match.groups()
    if any(
        not name[0].isalpha()
        or re.search(r"[0-9$₡]", name)
        or _NEGATIVE.search(name)
        or _UNSAFE.search(name)
        for name in (holder, owner)
    ):
        return review
    try:
        amount = canonical(paid, grouping=",")
        if currency.upper() != code.upper() or amount != canonical(debit, grouping=","):
            return review
        local_time = datetime.strptime(stamp, "%Y/%m/%d %H:%M:%S")
    except ValueError:
        return review
    return [
        {
            "status": "parsed",
            "_evidence": sha256(line.casefold().encode()).hexdigest(),
            "account_last4": account,
            "instrument_last4": card,
            "reference": reference,
            "local_time": local_time.isoformat(),
            "amount": amount,
            "amount_raw": paid,
            "currency": currency.upper(),
        }
    ]


TEMPLATE = Template(
    id="bac.payment.v1",
    parse=parse_payment,
    kind="card_payment",
    direction="debit",
    shape="local_payment",
    subject=lambda subject: subject.casefold() == "notificación de pago",
    senders=frozenset({"comprobante@baccredomatic.com"}),
)
