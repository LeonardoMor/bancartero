from bancartero.banks import Bank

from . import card, transfer

BANK = Bank(
    domains=frozenset({"multimoney.com"}),
    name="MultiMoney",
    senders=frozenset({"multimoneycr@multimoney.com"}),
    templates=(card.TEMPLATE, transfer.TEMPLATE),
)
