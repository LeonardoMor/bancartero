"""Original Bancartero parser for credits explicitly addressed to the destination."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.money import NUMBER, canonical, compact

CONTACT = "bncontacto@bncr.fi.cr"
DIGITAL = "bncontactodigital@bncr.fi.cr"
_STATIC = "BNCR – Comprobante de transacción"
_SUBJECT = re.compile(
    r"Comprobante de Transacción {1,2}([0-9]{1,2}/[0-9]{1,2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2})( [AP]M)?"
)
_LEGACY = "¡Usted ha recibido una transferencia! Estimado(a) Cliente: : "
_FOOTER = (
    " Usted puede verificar su transacción en el estado de cuenta de BN Internet Banking o BN Móvil "
    "Descargue ya la aplicación BN Más Cerca de Usted Todos los Derechos Reservados "
    "No imprima este comprobante si no es necesario, salvemos árboles."
)
_CREDIT = re.compile(
    rf"(?:(?P<legacy>{re.escape(_LEGACY)})|Estimado\(a\): (?P<recipient>[^:]{{1,120}}?)(?P<end>:| \. ) ?)"
    r"El Banco Nacional le (?(legacy)comunica|informa) que (?P<sender>[^:]{1,120}) realizó una transferencia electrónica a su cuenta "
    r"N°(?P<account>[0-9]{3}-[0-9]{2}-[0-9]{3}-[0-9]{6}-[0-9])(?P<dot>\.?) "
    r"La transferencia se realizó el día (?P<date>[0-9]{2}/[0-9]{2}/[0-9]{4}) a las (?P<time>[0-9]{2}:[0-9]{2}:[0-9]{2}) horas; "
    rf"por un monto de (?P<amount>{NUMBER}) Colones, "
    r"por concepto de (?P<memo>[^:]{1,180})\. El número de comprobante es (?P<reference>[0-9]{8})(?P=dot) Muchas gracias\."
)
_UNSAFE = re.compile(
    r"rechaz|deneg|declin|negad|devuelt|devol|revers|revert|anul|reembols|cancel|fallid|pendiente|programad|"
    r"futur|suspend|acreditar|despu[eé]s|no(?:proces|aprob|realiz|aplic|acredit)|"
    r"diferid|agendad|ma[ñn]ana|aplicar|procesar|en proceso|ser[aá] |transferencia|comprobante|monto|"
    r"\b(?:no|nunca|jam[aá]s|tampoco|saldo|cuenta|estado|crc|usd|eur|colones|d[oó]lares|d[eé]bito|cr[eé]dito)\b|[₡$€]|[0-9][.,][0-9]",
    re.IGNORECASE,
)


def parse_transfer(text: str) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    if "transferencia electrónica" not in line.casefold():
        return []
    review = [{"status": "needs_review", "reason": "invalid_transfer"}]
    legacy = line.startswith(_LEGACY)
    if legacy != line.endswith(_FOOTER):
        return review
    m = _CREDIT.fullmatch(line.removesuffix(_FOOTER))
    if not m or (m["end"] == " . ") != bool(m["dot"]):
        return review
    memo = m["memo"]
    if re.fullmatch(r"Transferencia [^\W\d_]{1,40}", memo):
        memo = memo.split()[1]
    if any(_UNSAFE.search(s) for s in (m["recipient"] or "", m["sender"], memo)):
        return review
    try:
        amount = canonical(m["amount"], limit=12)
        stamp = datetime.strptime(m["date"] + " " + m["time"], "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return review
    return [
        {
            "status": "parsed",
            "amount": amount,
            "amount_raw": m["amount"],
            "currency": "CRC",
            "local_time": stamp.isoformat(),
            "reference": m["reference"],
            "_source_name": m["sender"],
            "_concept": m["memo"],
            "account_last4": m["account"].replace("-", "")[-4:],
            "_layout": "static" if m["dot"] else "legacy" if legacy else "dated",
            "_evidence": sha256(line.encode()).hexdigest(),
        }
    ]


def headers_match(sender: str, subject: str, row: dict[str, str]) -> bool:
    if row["_layout"] == "static":
        return sender == CONTACT and subject == _STATIC
    m = _SUBJECT.fullmatch(subject)
    legacy = row["_layout"] == "legacy"
    if sender != DIGITAL or not m or bool(m[2]) != legacy:
        return False
    try:
        # Only the old 12-hour subject uses month/day; the body is always day/month.
        value = datetime.strptime(
            m[1] + (m[2] or ""), "%m/%d/%Y %I:%M:%S %p" if legacy else "%d/%m/%Y %H:%M:%S"
        )
    except ValueError:
        return False
    return value.isoformat() == row["local_time"]


TEMPLATE = Template(
    id="bn.transfer.v1",
    kind="transfer",
    direction="credit",
    shape="named_credit",
    parse=parse_transfer,
    subject=lambda s: s == _STATIC or bool(_SUBJECT.fullmatch(s)),
    headers_match=headers_match,
)
