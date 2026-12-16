from bancartero.banks import Bank

from . import card, payment, sinpe_received, sinpe_sent

BANK = Bank(
    domains=frozenset({"holawink.com"}),
    name="Wink",
    senders=frozenset({"transacciones@holawink.com"}),
    templates=(sinpe_received.TEMPLATE, sinpe_sent.TEMPLATE, card.TEMPLATE, payment.TEMPLATE),
)
