from dataclasses import replace

from bancartero.banks import Bank
from bancartero.banks.notices import notice

from . import dtr, payment, transfer, voucher

BANK = Bank(
    domains=frozenset({"bncr.fi.cr"}),
    name="Banco Nacional",
    senders=frozenset({transfer.CONTACT, transfer.DIGITAL}),
    templates=(
        replace(voucher.TEMPLATE, senders=frozenset({transfer.CONTACT})),
        transfer.TEMPLATE,
        dtr.TEMPLATE,
        payment.TEMPLATE,
        notice(
            "bn",
            transfer.CONTACT,
            "login",
            "bncr|inicio|sesion|banca",
            "sesion|fecha|hora|clave|contrasena|ip:",
            can_ignore=True,
        ),
        notice(
            "bn",
            transfer.CONTACT,
            "statement",
            "estado|cuenta",
            "estado de cuenta|adjunto|servicio",
            can_ignore=True,
        ),
    ),
)
