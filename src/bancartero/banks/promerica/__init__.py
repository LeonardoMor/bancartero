from bancartero.banks import Bank

from . import card

BANK = Bank(
    name="Promerica", senders=frozenset(("info@promerica.fi.cr",)), templates=(card.TEMPLATE,)
)
