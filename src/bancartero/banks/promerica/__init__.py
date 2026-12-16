from bancartero.banks import Bank

from . import card

BANK = Bank(
    domains=frozenset({"promerica.fi.cr"}),
    name="Promerica",
    senders=frozenset(("info@promerica.fi.cr",)),
    templates=(card.TEMPLATE,),
)
