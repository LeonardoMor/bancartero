import re
from datetime import datetime

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical


def parse(text: str) -> list[dict[str, str]]:
    match = re.fullmatch(
        r"(?P<local_time>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2})\|(?P<reference>[0-9]{10})\|"
        r"(?P<instrument_last4>[0-9]{4})\|(?P<merchant>[A-Za-z]+)\|(?P<currency>CRC) "
        rf"(?P<amount_raw>{NUMBER})",
        text.strip(),
    )
    if not match:
        return []
    try:
        datetime.fromisoformat(match["local_time"])
    except ValueError:
        return [{"status": "needs_review", "reason": "invalid_date"}]
    try:
        amount = canonical(match["amount_raw"])
    except ValueError:
        return [{"status": "needs_review", "reason": "invalid_amount"}]
    return [{"status": "parsed", "amount": amount, **match.groupdict()}]


TEMPLATE = Template(
    id="demo.receipt.v1",
    parse=parse,
    kind="card_purchase",
    direction="debit",
    shape="local_receipt",
    subject="Purchase",
)
