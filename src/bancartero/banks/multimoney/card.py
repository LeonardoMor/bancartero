# Original Bancartero implementation based on reconstructed MultiMoney notices.
import re
from datetime import datetime
from hashlib import sha256

from bancartero.banks import Template
from bancartero.banks.multimoney.status import UNSAFE_STATUS
from bancartero.money import NUMBER, canonical, compact

_FIRST = "Compraste con tu multimoney VISA"
_SECOND = "Tu compra fue realizada"
_DATE = r"[0-9]{2}-[0-9]{2}-[0-9]{4}"
_UNSAFE = re.compile(
    UNSAFE_STATUS
    + r"|hiciste una compra|tu compra fue realizada|nueva cuota|(?:fecha|comercio)\s*:|"
    r"\b(?:monto|referencia|usd|crc|eur|colones|d[oó]lares)\b|[¢₡$€]",
    re.IGNORECASE,
)
_CARD = re.compile(
    r"(?P<new>Tu compra fue realizada ¡)?Hola (?P<name>[^,:@!]{1,100})"
    r"(?(new)! Aquí te compartimos los detalles de tu compra con MultiMoney Visa:"
    r"|, Hiciste una compra con tu multimoney VISA) "
    rf"Fecha: (?P<time>{_DATE}, [0-9]{{2}}:[0-9]{{2}}:[0-9]{{2}}) "
    rf"Monto (?(new)de la )compra: ¢(?P<amount>{NUMBER}) Monto total: ¢(?P<total>{NUMBER}) "
    rf"Comercio: (?P<merchant>[^:@]{{1,120}}) Nueva cuota: ¢(?P<installment>{NUMBER}) "
    rf"Fecha de pago (?(new)de la )nueva cuota(?(new)(?P<star>\*)?): (?P<due>{_DATE}) "
    r"(?(star)\*La cuota puede variar en caso de tener montos flotantes\. )"
    r"¿No (?(new)reconocés esta compra|fuiste vos)\?(?: |$)"
)


def parse(text: str) -> list[dict[str, str]]:
    line = compact(text)
    if "Hiciste una compra" not in line and _SECOND not in line:
        return []
    review = [{"status": "needs_review", "reason": "invalid_card_purchase"}]
    m = _CARD.match(line)
    if not m:
        return review
    merchant = m["merchant"]
    if (
        not any(c.isalpha() for c in merchant)
        or sum(c.isdigit() for c in merchant) >= 8
        or re.search(r"[0-9][.,][0-9]|[<>]|\bcr[eé]dito\b", merchant, re.IGNORECASE)
        or any(
            _UNSAFE.search(value.replace("_", " "))
            for value in (m["name"], merchant, line[m.end() :])
        )
    ):
        return review
    try:
        amount = canonical(m["amount"], grouping=",", limit=12)
        if amount != canonical(m["total"], grouping=",", limit=12):
            return review
        if not re.fullmatch(r"0(?:[.,]00?)?", m["installment"]):
            canonical(m["installment"], grouping=",", limit=12)
        stamp = datetime.strptime(m["time"], "%d-%m-%Y, %H:%M:%S")
        datetime.strptime(m["due"], "%d-%m-%Y")
    except ValueError:
        return review
    return [
        {
            "status": "parsed",
            "currency": "CRC",
            "amount": amount,
            "amount_raw": m["amount"],
            "merchant": merchant,
            "local_time": stamp.isoformat(),
            "_evidence": sha256(m[0].rstrip().encode()).hexdigest(),
            "_subject": _SECOND if m["new"] else _FIRST,
        }
    ]


TEMPLATE = Template(
    id="multimoney.card.v1",
    kind="card_purchase",
    direction="debit",
    shape="merchant_seconds",
    subject=lambda s: s in (_FIRST, _SECOND),
    headers_match=lambda sender, subject, row: (
        sender == "multimoneycr@multimoney.com" and subject == row["_subject"]
    ),
    parse=parse,
)
