# Adapted from Movo’s Davivienda template (MIT; see THIRD_PARTY_NOTICES).
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/daviviendaAccount.js

import re

from bancartero.banks import Template

from .common import HEADER, MONEY, SUBJECT_TIME, TIME, fields, headers_match

_ACCOUNT = re.compile(
    HEADER
    + r"un (?P<action>débito|crédito) en su cuenta de ahorros terminada en (?P<suffix>[0-9]{4}) Fecha y hora: "
    + TIME
    + " "
    + MONEY
    + r" Concepto: (?P<concept>[^:@]{1,140}) Referencia: \[(?P<ref>[0-9]{6,7})\]"
)
_SUBJECT = re.compile("TRANSACCIÓN DAVIVIENDA " + SUBJECT_TIME + " [AP]M")


def _pad_hour(subject: str) -> str:
    return re.sub(r" ([0-9]):", r" 0\1:", subject)


def parse_account(text: str) -> list[dict[str, str]]:
    line = " ".join(text.split())
    if "en su cuenta" not in line:
        return []
    row = fields(text, _ACCOUNT)
    if not row:
        return [{"status": "needs_review", "reason": "invalid_account_movement"}]
    # An account debit for a card payment is not another purchase.
    concept = line.partition("Concepto: ")[2].partition(" Referencia:")[0]
    if row["direction"] == "debit" and "pago tarjeta" in concept.casefold():
        return [
            {
                "status": "needs_review",
                "reason": "possible_card_repayment",
                "_evidence": row["_evidence"],
            }
        ]
    return [row]


TEMPLATE = Template(
    id="davivienda.account.v1",
    kind="account_movement",
    direction="from_row",
    shape="local_transfer",
    subject=lambda s: bool(_SUBJECT.fullmatch(_pad_hour(s))),
    headers_match=lambda sender, s, row: headers_match(sender, _pad_hour(s), row),
    parse=parse_account,
)
