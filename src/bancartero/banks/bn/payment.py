"""Original Bancartero classifier for BN service payment receipts."""

from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import compact

from .transfer import CONTACT


def parse_payment(text: str) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    words = line.casefold()
    if not all(
        label in words
        for label in (
            "comprobante",
            "servicio",
            "fecha",
            "hora",
            "recibo",
            "monto",
            "pagado",
            "moneda",
        )
    ):
        return []
    # A receipt may describe a payment already reported by a card or account alert.
    return [
        {
            "status": "needs_review",
            "reason": "payment_source_unconfirmed",
            "_evidence": sha256(line.encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="bn.payment.v1",
    kind="service_payment",
    direction="none",
    shape="notice",
    # Both subject variants have four words. The receipt labels are in the body.
    subject=lambda s: len(s.split()) == 4 and all(word.isalpha() for word in s.split()),
    parse=parse_payment,
    senders=frozenset({CONTACT}),
)
