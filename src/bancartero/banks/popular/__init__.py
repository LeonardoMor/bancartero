from bancartero.banks import Bank
from bancartero.banks.notices import notice

from . import account, card, mobile, sinpe
from .common import NOTICES

BANK = Bank(
    domains=frozenset({"bpdc.fi.cr", "bancopopularinforma.fi.cr", "bancopopular.fi.cr"}),
    name="Banco Popular",
    senders=NOTICES.union(card.SUBJECTS, {"bpsinpe@bpdc.fi.cr", "bancamovil@bpdc.fi.cr"}),
    templates=(
        card.TEMPLATE,
        sinpe.TEMPLATE,
        mobile.TEMPLATE,
        account.TEMPLATE,
        notice(
            "popular",
            "bancamovil@bpdc.fi.cr",
            "login",
            "ingreso|exitos",
            "banca|hora|exitosa|transaccion",
            can_ignore=True,
        ),
        notice(
            "popular",
            "bancamovil@bpdc.fi.cr",
            "security_change",
            "cambio|contrasena|banca|movil",
            "cambio de contrasena|fecha|hora|transaccion",
            can_ignore=True,
        ),
    ),
)
