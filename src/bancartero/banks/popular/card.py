# Based on https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/popularCard.js
import re
from hashlib import sha256

from bancartero.banks import Template
from bancartero.money import NUMBER, compact

from .common import DATE, fields

_CARD = re.compile(
    r"Estimado \(a\) cliente, El Banco Popular le informa de la transacción realizada en "
    rf"(?P<merchant>[^:@]{{1,120}}) el (?P<time>{DATE} a las [0-9]{{2}}:[0-9]{{2}}), "
    r"con la tarjeta VISA (?:ORO PREF\. SIN P|INT\. PREF\. SIN) (?P<suffix>[0-9]{4}), Auth # [0-9]{6}, "
    rf"Ref # (?P<reference>[0-9]{{12}}), por (?P<amount>{NUMBER})(?P<currency>Colones|Dolares US)"
)
_SHORT = re.compile(
    r"El Banco Popular le informa de la transacción realizada en (?P<merchant>[^:@]{1,120}) el "
    rf"(?P<time>(?:{DATE}|[0-9]{{2}}-[0-9]{{2}}-[0-9]{{4}}) a las [0-9]{{2}}:[0-9]{{2}}), "
    r"con la tarjeta (?:VISA INT\. PREF\. SIN|VS) (?P<suffix>[0-9]{4}), Auth # [0-9]{6}, "
    rf"Ref # (?P<reference>[0-9]{{12}}), por (?P<amount>{NUMBER}) (?P<currency>CRC|USD|Colones|Dolares US)\. "
    r"En caso de dudas, favor llamar al 800-257-0422\.(?: Banco Popular)?"
)
# Whitespace-free fingerprints: HTML support footers truncate at p, pá or pág.
_FOOTERS = {
    "cf4d3a2ee0d2171dd15a5c1994eb811b3b9885b5ba6c156388deeac9d310c897",
    "ef35aff30057929784791f9a33835aeab2c8e46fdba294fffcc67c6509f66861",
    "1e8132407fd95caa166b4f66456ace93749fa938e270aab7ef405dad541281d5",
    "2c13db3c773c55e943667ed33399a2d5b9d1e1cf6cc365886420a94533bd086c",
}


def parse(text: str) -> list[dict[str, str]]:
    line, separator, footer = compact(text).partition(" Cualquier duda")
    if "con la tarjeta" not in line:
        return []
    if not separator and (short := _SHORT.fullmatch(line)):
        fmt = "%d-%m-%Y" if "-" in short["time"] else "%d/%m/%Y"
        return fields(line, _SHORT, fmt + " a las %H:%M")
    if sha256(("Cualquierduda" + "".join(footer.split())).encode()).hexdigest() not in _FOOTERS:
        return [{"status": "needs_review", "reason": "invalid_footer"}]
    return fields(line, _CARD, "%d/%m/%Y a las %H:%M")


SUBJECTS = {
    "tarjetabpnotifica@bancopopularinforma.fi.cr": "Transacción Tarjeta Crédito VISA BP",
    "popularvisa@bancopopularinforma.fi.cr": "Transacción Tarjeta Crédito BP",
    "popularvisa@bancopopular.fi.cr": "Transacción Tarjeta Crédito BP",
}

TEMPLATE = Template(
    id="popular.card.v1",
    parse=parse,
    kind="card_purchase",
    direction="debit",
    shape="card_minutes_ref12",
    senders=frozenset(SUBJECTS),
    headers_match=lambda sender, subject, row: SUBJECTS[sender] == subject,
)
