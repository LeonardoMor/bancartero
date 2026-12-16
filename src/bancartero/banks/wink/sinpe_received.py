# Layout: https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/winkSinpe.js
import re
from datetime import datetime

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

_RECEIPT = re.compile(
    r"(?:\*\|MC:SUBJECT\|\* )?Transferencia recibida ¡Hola Winker! "
    r"Recibiste una transferencia SINPE a tu cuenta de ahorros Wink\. "
    r"Estos son los detalles de la transacción: "
    rf"\*?Monto recibido:\*? (?P<amount>{NUMBER}) "
    r"(?P<unit>colones|dólares) \*?Cuenta de destino:\*? Cuenta de ahorros en (?P=unit) "
    r"\*?Número de comprobante:\*? (?P<reference>[0-9]{25}) "
    r"\*?Fecha y hora de la transferencia:\*? "
    r"(?P<stamp>[0-9]{2}/[0-9]{2}/[0-9]{4}, [0-9]{2}:[0-9]{2} [AP]M) \(hora de Costa Rica\)"
    r"(?: \*?Importante:\*? Este mensaje se genera de forma automática, por favor no respondás "
    r"a este correo\. Atentamente, \*?El equipo de WINK\*? ¿Te llegó este correo por error\? "
    r"Podés reportarlo con servicio al cliente a soporte@holawink\.com"
    r"(?: \( soporte@holawink\.com \))? Sos parte de la familia WINK\. Si necesitás "
    r"contactarnos haz \*?click aquí\*?(?: \( https://soporte\.holawink\.com/\S+ \))? "
    r"y tendrás acceso a nuestros canales de atención\."
    r"(?: \( (?:https?://\S+|soporte@holawink\.com) \))*)?"
)


def parse_received(text: str) -> list[dict[str, str]]:
    text = compact(text)
    if "Recibiste una transferencia SINPE" not in text:
        return []
    match = _RECEIPT.fullmatch(text)
    if not match:
        return [{"status": "needs_review", "reason": "invalid_receipt"}]
    try:
        amount = canonical(match["amount"], grouping=",")
    except ValueError:
        return [{"status": "needs_review", "reason": "invalid_receipt"}]
    try:
        when = datetime.strptime(match["stamp"], "%d/%m/%Y, %I:%M %p")
    except ValueError:
        return [{"status": "needs_review", "reason": "invalid_time"}]
    return [
        {
            "status": "parsed",
            "amount": amount,
            "amount_raw": match["amount"],
            "currency": "CRC" if match["unit"] == "colones" else "USD",
            "reference": match["reference"],
            "local_time": when.isoformat(timespec="minutes"),
            "_subject": "Transferencia recibida " + match["stamp"].replace(",", " -"),
        }
    ]


TEMPLATE = Template(
    id="wink.sinpe_received.v1",
    kind="transfer",
    direction="credit",
    shape="mobile_minutes",
    parse=parse_received,
    subject=lambda s: bool(
        re.fullmatch(r"Transferencia recibida \d{2}/\d{2}/\d{4} - \d{2}:\d{2} [AP]M", s)
    ),
    headers_match=lambda sender, subject, row: subject == row["_subject"],
)
