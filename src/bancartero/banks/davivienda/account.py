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
    + r" Concepto: (?P<concept>[^:@]{1,140}) Referencia: \[(?P<ref>[0-9]{7})\]"
)
_SUBJECT = re.compile("TRANSACCIÓN DAVIVIENDA " + SUBJECT_TIME + " [AP]M")


def parse_account(text: str) -> list[dict[str, str]]:
    if "en su cuenta" not in " ".join(text.split()):
        return []
    return [
        fields(text, _ACCOUNT)
        or {"status": "needs_review", "reason": "invalid_account_movement"}
    ]


TEMPLATE = Template(
    id="davivienda.account.v1",
    kind="account_movement",
    direction="from_row",
    shape="local_transfer",
    subject=lambda s: bool(_SUBJECT.fullmatch(s)),
    headers_match=headers_match,
    parse=parse_account,
)
