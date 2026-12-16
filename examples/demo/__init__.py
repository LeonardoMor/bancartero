from bancartero.banks import Bank

from . import purchase, receipt

BANK = Bank(
    domains=frozenset({"demo.invalid"}),
    name="Demo",
    senders=frozenset({"notify@demo.invalid"}),
    templates=(purchase.TEMPLATE, receipt.TEMPLATE),
)
