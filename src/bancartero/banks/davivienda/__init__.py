from dataclasses import replace

from bancartero.banks import Bank

from . import account, authorization, card, transfer

_VIRTUAL = frozenset({"bancavirtual@davivienda.cr"})
_CLIENTES = frozenset({"costarica_clientes@davivienda.cr"})
BANK = Bank(
    domains=frozenset({"davivienda.cr"}),
    name="Davivienda",
    senders=_VIRTUAL | _CLIENTES,
    templates=(
        replace(account.TEMPLATE, senders=_VIRTUAL),
        replace(card.TEMPLATE, senders=_VIRTUAL),
        replace(transfer.TEMPLATE, senders=_VIRTUAL),
        replace(authorization.TEMPLATE, senders=_CLIENTES),
    ),
)
