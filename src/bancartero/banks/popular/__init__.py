from bancartero.banks import Bank

from . import account, card, mobile, sinpe
from .common import NOTICES

BANK = Bank(
    domains=frozenset({"bpdc.fi.cr", "bancopopularinforma.fi.cr", "bancopopular.fi.cr"}),
    name="Banco Popular",
    senders=NOTICES.union(card.SUBJECTS, {"bpsinpe@bpdc.fi.cr", "bancamovil@bpdc.fi.cr"}),
    templates=(card.TEMPLATE, sinpe.TEMPLATE, mobile.TEMPLATE, account.TEMPLATE),
)
