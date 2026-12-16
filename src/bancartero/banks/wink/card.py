# Layout: https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/winkCard.js
import re

from bancartero.banks import Template


def parse_card(text: str) -> list[dict[str, str]]:
    if "Se registró una transacción con tu tarjeta." not in " ".join(text.split()):
        return []
    return [{"status": "needs_review", "reason": "missing_currency"}]


TEMPLATE = Template(
    id="wink.card.v1",
    kind="card_purchase",
    direction="debit",
    shape="notice",
    parse=parse_card,
    subject=lambda s: bool(
        re.fullmatch(
            r"Notificación de transacción en .+ \d{2}/\d{2}/\d{4} - \d{2}:\d{2} [AP]M", s
        )
    ),
)
