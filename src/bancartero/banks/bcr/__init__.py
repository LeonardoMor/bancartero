from bancartero.banks import Bank

from . import card, sinpe

BANK = Bank(
    name="BCR",
    senders=card.SENDERS | sinpe.SENDERS,
    templates=(card.TEMPLATE, sinpe.TEMPLATE),
)
