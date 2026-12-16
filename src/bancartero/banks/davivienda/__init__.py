from bancartero.banks import Bank

from . import account, card, transfer

BANK = Bank(
    name="Davivienda",
    senders=frozenset({"bancavirtual@davivienda.cr"}),
    templates=(account.TEMPLATE, card.TEMPLATE, transfer.TEMPLATE),
)
