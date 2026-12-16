# Original Bancartero recognition of Movo's currency-less BCR SINPE layout.
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/bcrSinpe.js

import re
from hashlib import sha256

from bancartero.banks import Template
from bancartero.money import NUMBER, compact

SENDERS = frozenset({"mensajero@bancobcr.com"})


def parse(text: str) -> list[dict[str, str]]:
    line = compact(text)
    if not line.startswith("Transacción SINPE MÓVIL ") or "Monto:" not in line:
        return []
    missing = re.search(rf"\bMonto: (?:{NUMBER}|\.[0-9]{{2}}) Motivo:", line)
    return [
        {
            "status": "needs_review",
            "reason": "missing_currency" if missing else "invalid_sinpe",
            "_evidence": sha256(line.encode()).hexdigest(),
        }
    ]


TEMPLATE = Template(
    id="bcr.sinpe.v1",
    parse=parse,
    kind="transfer",
    direction="none",
    shape="notice",
    subject="SINPEMOVIL - Notificación de transacción realizada",
    senders=SENDERS,
)
