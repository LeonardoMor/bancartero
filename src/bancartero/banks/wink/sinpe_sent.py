# Layout: https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/winkSinpe.js
import re

from bancartero.banks import Template


def parse_sinpe_sent(text: str) -> list[dict[str, str]]:
    if "Tu transferencia de SINPE móvil fue procesada correctamente." not in " ".join(
        text.split()
    ):
        return []
    return [{"status": "needs_review", "reason": "missing_time"}]


TEMPLATE = Template(
    id="wink.sinpe_sent.v1",
    kind="transfer",
    direction="debit",
    shape="notice",
    parse=parse_sinpe_sent,
    subject=lambda s: bool(
        re.fullmatch(r"Notificación de envío \d{2}/\d{2}/\d{4} - \d{2}:\d{2}", s)
    ),
)
