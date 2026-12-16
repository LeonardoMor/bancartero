"""Observed MultiMoney rate comparisons do not establish a transaction."""

from hashlib import sha256

from bancartero.banks import Template
from bancartero.banks.notices import _plain


def parse(text: str) -> list[dict[str, str]]:
    line = _plain(text)
    labels = ("tipo de cambio", "compra", "venta", "otras entidades", "referencia", "bccr", "₡")
    if not all(label in line for label in labels):
        return []
    return [
        {
            "status": "needs_review",
            "reason": "possible_exchange_activity",
            "_evidence": sha256(text.encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="multimoney.rate_comparison.v1",
    kind="notification",
    direction="none",
    shape="notice",
    senders=frozenset({"multimoneycr@multimoney.com"}),
    subject=lambda s: "dolar" in _plain(s),
    parse=parse,
)
