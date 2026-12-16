import re
from datetime import datetime

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical


def parse(text: str) -> list[dict[str, str]]:
    match = re.fullmatch(
        r"Purchase (?P<occurred_at>[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}-06:00) (?P<merchant>[A-Za-z]+) \*{4}"
        r"(?P<instrument_last4>[0-9]{4}) (?P<currency>USD|CRC) "
        rf"(?P<amount_raw>{NUMBER})",
        text.strip(),
    )
    if not match:
        return []
    try:
        datetime.fromisoformat(match["occurred_at"])
    except ValueError:
        return [{"status": "needs_review", "reason": "invalid_date"}]
    try:
        amount = canonical(match["amount_raw"])
    except ValueError:
        return [{"status": "needs_review", "reason": "invalid_amount"}]
    return [{"status": "parsed", "amount": amount, **match.groupdict()}]


TEMPLATE = Template(
    id="demo.purchase.v1",
    parse=parse,
    kind="card_purchase",
    direction="debit",
    shape="offset_card",
    subject="Purchase",
)
