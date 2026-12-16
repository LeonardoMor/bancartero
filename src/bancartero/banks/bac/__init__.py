from dataclasses import replace

from bancartero.banks import Bank

from . import card, local, payment, service, sinpe, withdrawal

_CARD_SENDERS = frozenset(
    {
        "notificacionbac@baccredomatic.cr",
        "notificacion@baccredomatic.cr",
        "notificacion@notificacionesbaccr.com",
    }
)
BANK = Bank(
    domains=frozenset({"baccredomatic.cr", "baccredomatic.com", "notificacionesbaccr.com"}),
    name="BAC",
    senders=_CARD_SENDERS
    | {
        "comprobante@baccredomatic.com",
        "alerta@baccredomatic.com",
        "notificacion@baccredomatic.com",
        "notificaciones@baccredomatic.cr",
        "notificaciones@baccredomatic.com",
    },
    templates=(
        replace(card.TEMPLATE, senders=_CARD_SENDERS),
        replace(sinpe.TEMPLATE, senders=_CARD_SENDERS | {"notificaciones@baccredomatic.cr"}),
        local.TEMPLATE,
        payment.TEMPLATE,
        service.TEMPLATE,
        withdrawal.TEMPLATE,
        withdrawal.CODE,
    ),
)
