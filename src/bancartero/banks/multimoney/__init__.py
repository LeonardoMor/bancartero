from bancartero.banks import Bank
from bancartero.banks.notices import notice

from . import card, exchange, transfer

BANK = Bank(
    domains=frozenset({"multimoney.com"}),
    name="MultiMoney",
    senders=frozenset({"multimoneycr@multimoney.com"}),
    templates=(
        card.TEMPLATE,
        transfer.TEMPLATE,
        notice(
            "multimoney",
            "multimoneycr@multimoney.com",
            "maintenance",
            "mantenimiento",
            "mantenimiento|servicio|disponible",
        ),
        notice(
            "multimoney",
            "multimoneycr@multimoney.com",
            "restoration",
            "servicio|restablec",
            "servicio|disponible|referencia",
        ),
        notice(
            "multimoney",
            "multimoneycr@multimoney.com",
            "data_update",
            "actualiza|datos",
            "actualizacion|servicio|datos",
        ),
        exchange.TEMPLATE,
    ),
)
