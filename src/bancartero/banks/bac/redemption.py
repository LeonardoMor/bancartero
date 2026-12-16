"""Original Bancartero classifier for BAC rewards redemption receipts."""

from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import compact


def parse_redemption(text: str) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    words = line.casefold()
    if not all(
        label in words
        for label in ("redención", "puntos", "tarjeta", "monto", "fecha", "referencia")
    ):
        return []
    # An applied request does not establish a posted monetary credit.
    return [
        {
            "status": "needs_review",
            "reason": "redemption_credit_unconfirmed",
            "_evidence": sha256(line.encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="bac.redemption.v1",
    kind="rewards_redemption",
    direction="none",
    shape="notice",
    parse=parse_redemption,
    subject=lambda s: (
        "comprobante" in s.casefold() and "redención" in normalize("NFC", s).casefold()
    ),
    senders=frozenset({"alerta@baccredomatic.com"}),
)
