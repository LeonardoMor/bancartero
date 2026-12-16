from dataclasses import replace

from bancartero.banks import Bank

from . import dtr, transfer, voucher

BANK = Bank(
    domains=frozenset({"bncr.fi.cr"}),
    name="Banco Nacional",
    senders=frozenset({transfer.CONTACT, transfer.DIGITAL}),
    templates=(
        replace(voucher.TEMPLATE, senders=frozenset({transfer.CONTACT})),
        transfer.TEMPLATE,
        dtr.TEMPLATE,
    ),
)
