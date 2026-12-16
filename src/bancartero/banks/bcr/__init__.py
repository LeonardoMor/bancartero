from bancartero.banks import Bank

from . import card, sinpe

BANK = Bank(
    domains=frozenset({"bancobcr.com"}),
    name="BCR",
    senders=card.SENDERS | sinpe.SENDERS,
    templates=(card.TEMPLATE, sinpe.TEMPLATE),
)
