# Adapted from Movo’s Davivienda template (MIT; see THIRD_PARTY_NOTICES).
# https://github.com/jbrown230/Movo/blob/4352efcd7063722c6ae268f5d2318bd62d28ec61/web/src/domain/emailParser/templates/daviviendaCard.js

import re

from bancartero.banks import Template

from .common import HEADER, MONEY, SUBJECT_TIME, TIME, fields, headers_match

_CARD = re.compile(
    HEADER
    + r"una transacción en: Comercio: (?P<merchant>[^:@]{1,128}) Ciudad y País: (?P<city>[^:@]{1,90}), [A-Z]{2} Fecha y Hora: "
    + TIME
    + r" Marca de Tarjeta: Tarjeta (?:VISA|MASTERCARD) terminada en \*(?P<suffix>[0-9]{4}) Autorización: [0-9]{6} Referencia: (?P<ref>[0-9]{7}) "
    + MONEY
)
_SUBJECT = re.compile(
    "Notificación por transacción de Davivienda(?: " + SUBJECT_TIME + " [AP]M)?"
)


def parse_card(text: str) -> list[dict[str, str]]:
    if "Marca de Tarjeta:" not in " ".join(text.split()):
        return []
    return [
        fields(text, _CARD) or {"status": "needs_review", "reason": "invalid_card_purchase"}
    ]


TEMPLATE = Template(
    id="davivienda.card.v1",
    kind="card_purchase",
    direction="debit",
    shape="local_card_seconds",
    subject=lambda s: bool(_SUBJECT.fullmatch(s)),
    headers_match=headers_match,
    parse=parse_card,
)
