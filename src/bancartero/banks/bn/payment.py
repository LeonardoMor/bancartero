"""Original Bancartero classifier for BN service payment receipts."""

from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.mail import HTMLText, html_text
from bancartero.money import compact

from .transfer import CONTACT


def parse_payment(text: str) -> list[dict[str, str]]:
    # BN also sends the HTML table literally in the text/plain alternative.
    if not isinstance(text, HTMLText) and "<table" in text.casefold():
        try:
            text = html_text(text)
        except AssertionError, ValueError:
            return []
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
    # The receipt is not a transaction source, even without a matching voucher.
    return [
        {
            "status": "ignored",
            "reason": "service_payment_receipt",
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
    can_ignore=True,
    senders=frozenset({CONTACT}),
)
