from bancartero.banks import Bank

from . import card

BANK = Bank(
    name="BAC",
    senders=frozenset(
        (
            "notificacionbac@baccredomatic.cr",
            "notificacion@baccredomatic.cr",
            "notificacion@notificacionesbaccr.com",
        )
    ),
    templates=(card.TEMPLATE,),
)
