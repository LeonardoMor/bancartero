"""Both accounts are shown, but the notice does not identify the reader's side."""

import re

from bancartero.banks import Template

from .common import SUBJECT_TIME

_SUBJECT = re.compile(r"TRANSFERENCIA REALIZADA(?: \| " + SUBJECT_TIME + r" [ap]\.m\.)?")


def parse_transfer(text: str) -> list[dict[str, str]]:
    line = " ".join(text.split())
    if (
        not line.startswith(
            "Estimado cliente Deseamos notificarle que se realizó la siguiente transacción: Cuenta origen:"
        )
        or " Cuenta destino:" not in line
    ):
        return []
    return [{"status": "needs_review", "reason": "unclear_direction"}]


TEMPLATE = Template(
    id="davivienda.transfer.v1",
    kind="transfer",
    direction="none",
    shape="notice",
    subject=lambda s: bool(_SUBJECT.fullmatch(s)),
    parse=parse_transfer,
)
