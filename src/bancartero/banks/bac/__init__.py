from dataclasses import replace

from bancartero.banks import Bank

from . import card, local, sinpe

_CARD_SENDERS = frozenset(
    {
        "notificacionbac@baccredomatic.cr",
        "notificacion@baccredomatic.cr",
        "notificacion@notificacionesbaccr.com",
    }
)
BANK = Bank(
    name="BAC",
    senders=_CARD_SENDERS
    | {"notificaciones@baccredomatic.cr", "notificaciones@baccredomatic.com"},
    templates=(
        replace(card.TEMPLATE, senders=_CARD_SENDERS),
        replace(sinpe.TEMPLATE, senders=_CARD_SENDERS | {"notificaciones@baccredomatic.cr"}),
        local.TEMPLATE,
    ),
)
