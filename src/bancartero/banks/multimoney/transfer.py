"""MultiMoney receipts, confirmed Smart deposits and applied real-time debits."""

import re
from datetime import datetime
from hashlib import sha256
from unicodedata import normalize

from bancartero.banks import Template
from bancartero.banks.multimoney.status import UNSAFE_STATUS
from bancartero.money import NUMBER, canonical, compact

_CURRENT = "Transacción realizada"
_OLD = "¡Transferencia Exitosa!"
_HELLO = r"Transacción realizada Hola [^,:@]{1,100}, "
_DETAILS = r"Conocé más detalles sobre la operación realizada : Resumen de operación: "
_MONEY = rf"(?P<sign>[¢$])(?P<amount>{NUMBER})"
_TIME = r"(?P<time>[0-9]{2}/[0-9]{2}/[0-9]{4} [0-9]{2}:[0-9]{2}:[0-9]{2})"
_REF = r"(?P<ref>[0-9]{25})"
_SUMMARY = rf"Monto: {_MONEY} Fecha: {_TIME} Referencia: {_REF}"
_ACCOUNT = r"CR(?:[0-9]{16}|(?:[0-9]{2})?\*{4})[0-9]{4}"
_HOLDER = r"[^:@]{1,120}"
_SOURCE = rf"(?P<currency>CRC|USD) (?P<origin>{_ACCOUNT})"
_DEST = rf"(?P=currency) (?P<account>{_ACCOUNT})"
_ACCOUNTS = (
    rf" Cuenta origen: Titular: (?P<source_holder>{_HOLDER}) Cuenta: {_SOURCE}"
    rf" Cuenta destino: Titular: (?P<destination_holder>{_HOLDER}) Cuenta: {_DEST}"
)
_RECEIPT = r"Concepto: (?P<concept>[^:@]{1,180}) " + _SUMMARY + _ACCOUNTS
_CREDIT = re.compile(
    _HELLO
    + r"Recepción de fondos (?:Aquí más detalles sobre la transferencia realizada: Resumen de operación: |"
    + _DETAILS
    + ")"
    + _RECEIPT
)
_NOTICE = re.compile(_HELLO + "Notificación de transferencia " + _DETAILS + _RECEIPT)
_DEBIT = re.compile(
    _HELLO
    + r"Notificación de transferencia Te informamos que se aplicó un débito en tiempo real a tu cuenta\. "
    + _DETAILS
    + r"Cuenta: (?P<account>CR[0-9]{2}\*{4}[0-9]{4}) Concepto: (?P<concept>Débito aplicado por otra entidad financiera) "
    + _SUMMARY
)
_BAR = " " + "-" * 50 + " "
_LEGACY = re.compile(
    r"¡Hola![^:@]{1,100} Recepción de fondos Resumen de Operación Concepto (?P<concept>[^:@]{1,180})"
    rf"{_BAR}Monto {_MONEY}{_BAR}Fecha {_TIME}{_BAR}Referencia {_REF}"
    rf" Cuenta Origen Titular (?P<source_holder>{_HOLDER}){_BAR}Cuenta {_SOURCE}"
    rf" Cuenta Destino Titular (?P<destination_holder>{_HOLDER}){_BAR}Cuenta {_DEST}"
)
_FOOTERS = (
    " Recordá que en la app recibís tres veces más intereses ",
    " ¿No fuiste vos? ",
    " MultiMoney Smart es un producto de Financiera MultiMoney S.A., ",
    " Smart es un producto seguro de Financiera MultiMoney S.A., ",
    " Financiera MultiMoney S.A., es una entidad supervisada por la ",
)
_BAD = re.compile(
    UNSAFE_STATUS + r"|agendad|futur",
    re.IGNORECASE,
)


def parse_transfer(text: str) -> list[dict[str, str]]:
    line = compact(normalize("NFC", text))
    review = [{"status": "needs_review", "reason": "invalid_transfer"}]
    if (
        _BAD.search(line)
        or line.casefold().count("referencia") != 1
        or line.casefold().count("monto") != 1
    ):
        return review
    legacy = line.startswith("¡Hola!")
    match = (_LEGACY if legacy else _CREDIT).match(line)
    if not match and not legacy:
        match = _DEBIT.match(line)
    if not match and not legacy:
        notice = _NOTICE.match(line)
        if notice and "INVERSIÓN VISTA SMART" in notice["concept"]:
            match = notice
    if not match:
        if (
            line.startswith(_CURRENT)
            and "Notificación de transferencia" in line
            and "Cuenta origen:" in line
            and "Cuenta destino:" in line
        ):
            return [{"status": "needs_review", "reason": "ambiguous_direction"}]
        return review
    footer = line[match.end() :]
    if not footer.startswith(" Encontranos por tu canal favorito " if legacy else _FOOTERS):
        return review
    currency = "CRC" if match["sign"] == "¢" else "USD"
    if match.groupdict().get("currency", currency) != currency:
        return review
    try:
        amount = canonical(match["amount"], grouping=",", limit=12)
        when = datetime.strptime(match["time"], "%d/%m/%Y %H:%M:%S")
    except ValueError:
        return review
    row = {
        "status": "parsed",
        "_concept": match["concept"],
        "amount": amount,
        "amount_raw": match["amount"],
        "currency": currency,
        "direction": "debit" if match.re is _DEBIT else "credit",
        "reference": match["ref"],
        "local_time": when.isoformat(),
        "account_last4": match["account"][-4:],
        "_subject": _OLD if legacy else _CURRENT,
        "_evidence": sha256(match[0].encode()).hexdigest(),
    }
    if match.re is not _DEBIT:
        row.update(
            _source_holder=match["source_holder"],
            _destination_holder=match["destination_holder"],
            counterparty_account_last4=match["origin"][-4:],
        )
    return [row]


TEMPLATE = Template(
    id="multimoney.transfer.v1",
    kind="transfer",
    direction="from_row",
    shape="account_seconds_ref25",
    parse=parse_transfer,
    subject=lambda s: s in (_CURRENT, _OLD),
    headers_match=lambda sender, subject, row: subject == row["_subject"],
)
