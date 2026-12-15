from bancartero.banks import Bank

from . import purchase, receipt

BANK = Bank(
    name="Demo",
    senders=frozenset({"notify@demo.invalid"}),
    templates=(purchase.TEMPLATE, receipt.TEMPLATE),
)
