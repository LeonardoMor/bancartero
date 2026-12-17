# Based on https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/tests/fixtures/popularMails.js
import re

from bancartero.banks import Template
from bancartero.money import NUMBER, compact

from .common import NOTICES, fields

_ACCOUNT = re.compile(
    r"Estimado \(a\) (?P<name>[^:@]{1,100}): El Banco Popular le informa que se le "
    r"(?P<action>acredito a|debito de) su cuenta \*{6}(?P<account>[0-9]{4}), "
    rf"un monto de (?P<amount>{NUMBER}) en moneda (?P<currency>CRC|USD) a las "
    r"(?P<time>[0-9]{2}:[0-9]{2} del dia [0-9]{2} [A-Z]{3} [0-9]{4}), "
    r"codigo de transaccion (?P<reference>[0-9]{25}|FT[0-9]{5}[A-Z]{5})\. Cualquier consulta o duda sobre la "
    r"transaccion, (?:escribanos a popularenlinea@bp\.fi\.cr o bien )?comuniquese al telefono "
    r"2202-2020\. Gracias por utilizar los productos y/o servicios del Banco Popular\."
)


def parse(text: str) -> list[dict[str, str]]:
    line = compact(text)
    if "su cuenta" not in line:
        return []
    [row] = fields(line, _ACCOUNT, "%H:%M del dia %d %b %Y")
    if row.get("reference", "").startswith("FT") and (
        row["direction"] != "debit" or row["currency"] != "CRC"
    ):
        return [{"status": "needs_review", "reason": "invalid_transaction"}]
    return [row]


TEMPLATE = Template(
    id="popular.account.v1",
    parse=parse,
    kind="account_movement",
    direction="from_row",
    shape="account_minutes",
    subject="Notificacion de Transaccion BPDC",
    senders=NOTICES,
)
