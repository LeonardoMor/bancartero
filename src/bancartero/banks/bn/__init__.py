from bancartero.banks import Bank

from . import voucher

BANK = Bank(
    name="Banco Nacional",
    senders=frozenset({"bncontacto@bncr.fi.cr"}),
    templates=(voucher.TEMPLATE,),
)
