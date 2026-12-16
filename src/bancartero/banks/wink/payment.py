# Layout: https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/winkCardPayment.js
from bancartero.banks import Template


def parse_payment(text: str) -> list[dict[str, str]]:
    if "¡Pago de tarjeta de crédito exitoso!" not in " ".join(text.split()):
        return []
    return [{"status": "needs_review", "reason": "missing_time"}]


TEMPLATE = Template(
    id="wink.payment.v1",
    kind="card_payment",
    direction="debit",
    shape="notice",
    parse=parse_payment,
    subject="Pago de tarjeta de crédito exitoso",
)
