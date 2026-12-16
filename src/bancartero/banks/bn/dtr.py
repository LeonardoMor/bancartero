# Original Bancartero review rule for BN DTR confirmations.

"""BN SINPE DTR confirmation: no explicit account-relative debit or credit."""

from bancartero.banks import Template


def parse_dtr(text: str) -> list[dict[str, str]]:
    if "la transferencia SINPE DTR realizada a la cuenta" not in " ".join(text.split()):
        return []
    return [{"status": "needs_review", "reason": "unclear_direction"}]


TEMPLATE = Template(
    id="bn.dtr.v1",
    kind="transfer",
    direction="none",
    shape="notice",
    parse=parse_dtr,
    subject="Transferencia SINPE DTR procesada satisfactoriamente",
    senders=frozenset({"bncontacto@bncr.fi.cr"}),
)
